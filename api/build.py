"""Puts the API together from its settings, secrets, bundle and services."""

import json
import logging
from pathlib import Path

from fastapi import FastAPI
from redis import Redis
from redis.backoff import NoBackoff
from redis.retry import Retry

from api.app import create_app
from api.breaker import Breaker
from api.kafka_log import KafkaLog, producer_settings
from api.log import say
from api.repeats import PostgresRepeats, connection_text
from api.service import DecisionService
from api.settings import REPO, Deployment, LiveConfig, Secrets
from api.spool import Spool
from engine.decisions.hard_rules import HardRules, load_hard_rules
from engine.economics import load_economics
from engine.features.payment import Payment
from engine.features.registry import Registry
from engine.live import LiveEngine
from engine.live_state import LiveState
from engine.rules import Rules, TunedRules, load_rule_book
from engine.scoring.bundle import BundleError
from engine.serving import LIVE, Live, load_live

CHOSEN = REPO / "config" / "chosen.json"


def load_engine(config: LiveConfig, registry: Registry, folder: Path = LIVE) -> LiveEngine:
    """Load the bundle, or go on with the rules if it is damaged (section 10 of docs/PRD.md)."""
    live: Live | None = None
    try:
        live = load_live(folder, registry)
    except BundleError:
        say("the bundle did not load, so the rules decide", level=logging.ERROR, error=True)
    tuned = TunedRules.model_validate(json.loads(CHOSEN.read_text(encoding="utf-8"))["rules"])
    engine = LiveEngine(
        live,
        Rules(load_rule_book(), tuned, registry),
        HardRules(load_hard_rules(), registry),
        load_economics(),
        config.fallback,
        registry,
    )
    warm_up(engine, registry)
    return engine


def warm_up(engine: LiveEngine, registry: Registry) -> None:
    """Score a made-up payment with each model, so that the first real one is not slow."""
    end = "a" * 16
    payment = Payment(
        payment_id=f"pay_{end}",
        amount_paise=100,
        card_id=f"crd_{end}",
        device_id=f"dev_{end}",
        merchant_id=f"mer_{end}",
        address_id=f"net_{end}",
        category=registry.settings.categories[0],
        channel=registry.settings.channels[0],
        card_age_days=1,
        shipping_matches=True,
    )
    unknown = engine.measures.unanswered(payment, 0)
    for found in (unknown, unknown._replace(answered=True)):
        engine.decide(payment, found, 0)


def valkey_client(
    host: str, user: str, password: str, wait_ms: int, connections: int, port: int = 6379
) -> Redis:
    """Return a client that gives up at once. The breaker and the fallback do the rest."""
    seconds = wait_ms / 1_000
    return Redis(
        host=host,
        port=port,
        username=user,
        password=password,
        socket_timeout=seconds,
        socket_connect_timeout=seconds,
        retry=Retry(NoBackoff(), 0),
        max_connections=connections + 4,
        driver_info=None,  # naming itself needs a right that this login does not have
    )


def build(
    where: Deployment, secrets: Secrets, config: LiveConfig, registry: Registry
) -> tuple[FastAPI, DecisionService]:
    deadlines = config.deadlines
    client = valkey_client(
        where.valkey_host,
        where.valkey_user,
        secrets.valkey,
        deadlines.valkey_ms,
        config.load.threads,
    )
    pipeline = where.clock == "pipeline"
    service = DecisionService(
        load_engine(config, registry),
        registry,
        LiveState(
            client,
            registry,
            space=where.space,
            clock=where.clock,
            keep_hours=config.repeats.valkey_keep_hours,
        ),
        PostgresRepeats(
            connection_text(
                where.postgres_host, where.postgres_user, secrets.postgres, where.postgres_database
            ),
            Breaker(config.breaker.failures),
            retry_seconds=config.breaker.probe_ms / 1_000,
        ),
        KafkaLog(producer_settings(where.kafka_servers, "api", secrets.kafka)),
        Spool(where.spool, config.spool.most_megabytes * 1_000_000),
        config,
        pipeline=pipeline,
    )
    app = create_app(
        service,
        secrets.service_token,
        config,
        decisions=where.decisions == "on",
        pipeline=pipeline,
    )
    return app, service
