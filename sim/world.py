"""Builds everything in a world that exists before the first payment."""

from dataclasses import dataclass

from sim.config import SimConfig
from sim.ids import Ids
from sim.people import Card, Group, build_cards, build_groups
from sim.shops import Merchants, ShopFinder, build_merchants
from sim.streams import Streams
from sim.things import Addresses, Devices


@dataclass(frozen=True)
class World:
    config: SimConfig
    streams: Streams
    ids: Ids
    merchants: Merchants
    finder: ShopFinder
    hostels: tuple[Group, ...]
    households: tuple[Group, ...]
    cards: tuple[Card, ...]
    devices: Devices
    addresses: Addresses


def build_world(config: SimConfig, seed: int) -> World:
    streams = Streams(seed)
    merchants = build_merchants(config, streams)
    hostels, households = build_groups(config, streams)
    return World(
        config=config,
        streams=streams,
        ids=Ids(seed),
        merchants=merchants,
        finder=ShopFinder(merchants, len(config.categories), len(config.cities.tiers)),
        hostels=tuple(hostels),
        households=tuple(households),
        cards=build_cards(config, streams, hostels, households),
        devices=Devices(config.world.cards, len(households)),
        addresses=Addresses(config, len(hostels), len(households)),
    )
