"""One payment as the bank sees it. The fields are the columns of the public table, in order."""

from typing import NamedTuple


class PublicPayment(NamedTuple):
    payment_id: str
    time_ms: int
    amount_paise: int
    card_id: str
    device_id: str
    merchant_id: str
    address_id: str
    email_domain_id: str
    merchant_category: str
    city_tier: int
    card_age_days: int
    age_band: str
    channel: str
    shipping_city_matches: bool
