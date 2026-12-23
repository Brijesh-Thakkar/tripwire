# Simulator spec

**DRAFT, not frozen.** SIM-5 freezes this file and its settings, with a hash, before any model is trained. Until then both can change.

This part covers the world and its genuine customers. Fraud, reactions to decisions and labels are not built yet, so they are not described here.

Everything is simulated. Every setting is an assumption, not a measurement. The values and the reason for each are in [config/sim.toml](../config/sim.toml), and [config/seeds.toml](../config/seeds.toml) holds the six development seeds. A world can override any value, as [config/worlds/tiny.toml](../config/worlds/tiny.toml) does.

## Ground rules

- **Randomness:** one stream for each world seed, entity kind, entity number and purpose. See [0005](decisions/0005-simulator-randomness.md).
- **Time:** whole milliseconds since midnight in India on day 0, which is a Monday. There is no daylight saving and no real calendar date.
- **Money:** whole paise, from 1 paisa to ₹10,00,000, and never above the card's own limit.
- **IDs:** a three-letter prefix, `_`, and 16 characters from a hash of the seed and the entity's number. All have 20 characters.
- **Volume:** each card's activity comes from the settings and its own streams. Volumes are never scaled to a total that was drawn, because that would tie every card to every other.

## The world

| Part | Rule |
| --- | --- |
| Cities | 12 cities in 3 tiers. Larger ones have more customers, shops and mobile addresses |
| Merchants | 1,500 in 10 categories. Each is online or in one city, with its own popularity and price level |
| Cards | 12,000, each with one user, a home city, an age band, an email domain, a spending level, an activity level and a limit |
| Limits | About 150 times the card's usual amount, at least 60 times, in steps of ₹1,000 |
| New cards | 12% start at an even rate during the world. The others are up to ten years old |
| Hostels | 6, with 60 to 200 cards each, behind one address |
| Families | 15% of cards, in groups of 2 to 4, with one home address and one shared device |
| Mobile addresses | 300. Each serves one city |

Nobody is in both a hostel and a family.

## Genuine payments

1. **Sessions.** The number for a card each day is Poisson. Its mean is the card's activity, times the weekday, times 2 in a festival. The hour follows one daily pattern, shifted a little for each customer.
2. **Bursts.** 3% of sessions have 2 to 5 payments within 10 minutes, from one place. The rest have one.
3. **Category, then channel.** Each category has its own share of online payments. Online means a web page or an app.
4. **Shop.** 70% of payments go to one of the customer's 4 favourites for that category. The rest go to any shop, by popularity.
5. **Amount.** Log-normal around the category's median, times the customer's and the shop's level, then rounded to a price ending in 9, a round price or exact paise. A wish above the card's limit becomes a payment at 30% to 95% of it.
6. **Device and address.** Payments in shops use the phone and a mobile address. Online ones may use another device, and come from home 70% of the time.
7. **Subscriptions.** 20% of cards have 1 to 3 plans, each with one shop, one price and one time of day, every 7 or 30 days.

## Messy behaviour

| Behaviour | Rule |
| --- | --- |
| Festivals | Days 32 to 37 and 88 to 93, counted from 0. Shopping doubles |
| Second device | 25% of cards, for 35% of their online shopping |
| Family device | 15% of cards, for 35% of their online shopping |
| New phone | 10% of cards replace the phone at a random moment |
| Trip | 8% of cards, once, for 2 to 10 days in another city: new address, no favourites, amounts times 1.6, 1.5 times as many sessions |
| First large purchase | 5% of cards, once, at 10 to 40 times their usual amount |
| Card check | 1.5% of shopping payments are ₹1 or ₹2, taken by an online shop |
| Shipping | The city differs in 6% of all payments, and in 20% during festivals. Only online payments can differ |

Retries after a decline come with the reactions.

## What the bank sees

The public table has the payment ID, time, amount, card, device, merchant, network address, email domain, merchant category, city tier, card age in days, age band, channel, and whether the shipping city matches. The hidden table has one true-or-false column for each fact above, joined by payment ID. The two are separate tables today. The separate store that SIM-4 asks for is not built yet.

`sim/walk.py` hands out the public table one minute at a time, quiet minutes included. These are intentions: a later decision may change what happens.

## Known simplifications

- Payments in shops are made by phone, so there are no shared shop terminals.
- City tier is the customer's home city, also on a trip.
- Age band and city tier change amounts a little, and nothing else. Hostel residents have the same mix of ages as everyone.
- Home addresses never change, although real ones do.
- A card that pays rarely may have a trait that none of its payments show. `make sim-report` gives both rates and flags each one that misses its target.
