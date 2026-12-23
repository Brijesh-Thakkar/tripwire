# Simulator spec

**FROZEN on 2026-12-23,** before any model was trained (SIM-5). [config/sim-freeze.json](../config/sim-freeze.json) holds the SHA-256 of this file, the settings and the code in `sim/`. A later change needs a dated reason in [simulator-changes.md](simulator-changes.md) and a rerun of every result.

Everything is simulated. Every setting is an assumption, not a measurement. The values and the reason for each are in [config/sim.toml](../config/sim.toml), and [config/seeds.toml](../config/seeds.toml) holds the six development seeds. A world can override any value, as [config/worlds/tiny.toml](../config/worlds/tiny.toml) does.

## Ground rules

- **Randomness:** one stream for each world seed, entity kind, entity number and purpose. Attackers are entities, like cards. Reactions use a stream named by a payment. See [0005](decisions/0005-simulator-randomness.md).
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
6. **Device and address.** "Shop" payments are made with a phone wallet that asks the bank online. That is why they are in scope, and why they have a device and an address. They use the phone and a mobile address. Online ones may use another device, and come from home 70% of the time.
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

## Fraud

Fraud is 0.3% of payments when everything is approved. Each type has a share of that, and the number of attackers follows from the settings alone. Fraud is more common than in life, so that tests have enough cases. The numbers were chosen from the PRD's descriptions, before any rule or model existed.

| Type | Share | Rule |
| --- | --- | --- |
| F1 takeover, new device | 20% | One card, 2 to 5 payments within 6 hours, a median of 2.5 times the card's usual amount. A new device |
| F2 takeover, same device | 12% | One card, 2 to 4 payments within 12 hours, a median of 2 times the usual amount. The victim's phone, and the victim's home or mobile address |
| F3 card testing | 26% | One device tries 15 to 45 cards, 2 to 15 seconds apart. 55% of tests are tiny: half of those ₹1 or ₹2, like a genuine card check, and half around ₹20. The other 45% look like ordinary online purchases |
| F4 cash-out | 9% | Some cards whose test was approved, 2 to 48 hours later: 1 to 3 payments within 5 hours, a median of 3 times the usual amount, from another device |
| F5 ring | 15% | 2 to 5 devices, 8 to 40 cards and 1 to 3 colluding online shops, over 3 to 14 days. Each card pays 1 to 3 times within a day |
| F6 first-party | 10% | A real customer's real payment, picked at random, that the customer denies later. Nothing about the payment changes |
| F7 slow drain | 5% | One card, the same small amount (median about ₹250) at the same shop every 2 to 4 days, for up to 28 days |
| F8 compromised shop | 3% | 10 to 25 cards that paid at one shop in the 20 days before are misused elsewhere, 1 to 10 days later, 1 to 3 payments each |

- **F7 and F8** exist only if `fraud.new_types` is on, which only test worlds do, and only from day 80, counted from 0. Elsewhere their share goes to the other types in proportion.
- **Success leads to more.** After an approval, F1, F2, F4, F5 and F8 pay again with a chance of 30%, up to 3 times in a row, 2 minutes to 3 hours later, for 0.7 to 1.3 times the last amount.
- **Reports stop fraud,** so 12% of the planned F1, F2, F4, F5 and F8 payments never happen. That share was measured on the development worlds with everything approved, and only sets the number of attackers.

### How fraud hides

- Prices, shops, mobile addresses, IDs and card facts come from the same code as for genuine payments. Times have milliseconds.
- The category follows the amount: a thief spends a sum where people usually spend such sums. So size and rounding fit together as they do for customers.
- 60% of attackers use a mobile address that many customers share. The others have their own.
- 40% copy the victim's favourite shops and usual hours. The others pay at any hour.
- The shipping city differs in 10% to 35% of payments, by type. It never does for F3 and F7.
- The real customer goes on using the card.

## Decisions and reactions

`sim/loop.py` walks through the world one minute at a time. Within a minute it hands the policy one public record after another, in order of time, so each payment can see the ones before it, reactions included. The policy answers approve, block or review.

| Who | What | Rule |
| --- | --- | --- |
| Fraudster | After a decline | 35% give the card up. The others retry 1 to 15 minutes later: 50% ask for 30% to 80% of the amount, 30% go to another shop, 20% use another device. After 4 retries in a row they give up |
| Fraudster | Limits | F2 cannot change the device. A ring never leaves its shops. F4 needs an approved test |
| Customer | After a block | 50% retry the same purchase within 10 minutes. The others drop it |
| Customer | After 3 blocks within 7 days | The card is put away for 14 days, and purchases planned for that time are lost |
| Both | A held payment | They wait for the answer |

Each reaction is drawn from a stream named by the payment, so two policies that decide the same about the same payment get the same reaction. F6 customers react as customers.

**Reviews.** 30 a day, first come, first served, by the day of the payment. The answer comes at an even rate within 30 minutes. The analyst wrongly releases 10% of frauds and refuses 5% of genuine payments. A held payment without a free slot waits 30 minutes, and then the policy itself chooses approve or block.

**Schedule (SIM-8).** The rules decide on days 1 to 60. Then the model trains on the labels that have arrived, decides, and retrains every 14 days. Results cover days 61 to 120.

## Labels

Labels are an append-only list: payment ID, value, source, when it happened (the time of the payment) and when we learned it.

- **Customer reports:** every approved fraud is reported once. 60% within 5 days, 90% within 30 and all by 120, with straight lines between these points. Reports that arrive after the last day are kept with their time.
- **No report** for a blocked fraud, or for a genuine payment.
- **F6:** 5% of reports are overturned 10 to 40 days later. That adds a row with the value genuine. The truth does not change.
- **F7:** the customer overlooks a drain as a whole, so all its payments share the delay of the first one.
- **Analysts:** each review adds a label with the verdict, right or wrong, at the time of the answer.
- **A reported card** is closed to fraudsters for good.

`LabelHistory.known_at(T)` is the only way to read labels.

## Truth and costs

Whether a payment is fraud, of which type and by whom is stored in `sim/truth.py`. Only `sim/scorer.py` opens it. Costs come from what happened, in whole paise, with the assumptions in [config/economics.yaml](../config/economics.yaml):

| Cost | Charged for |
| --- | --- |
| Fraud loss | Each approved fraud: its amount, times the share that the bank carries (100%) |
| Claim | Each approved fraud: ₹300 |
| Lost income | 2% of each genuine purchase that never happened. A block whose retry works loses no income. Purchases missed while a card is put away do |
| Annoyance | Each genuine payment that was refused, by the policy or by an analyst: ₹150 |
| Review | Each payment that an analyst looked at: ₹60 |
| Waiting | Each genuine payment that was held: ₹20 |

- A blocked fraud costs nothing. F6 counts as fraud everywhere, so blocking it costs nothing either, although its customer may put the card away.
- **False-alarm rate:** the share of genuine payments that were blocked or held.
- **Fraud value stopped:** the share of attempted fraud value that was refused. Retries count as attempts.
- After every minute: attempted = genuine approved + fraud approved + blocked + held. Otherwise the run stops with an error.
- **Reference policies (SIM-9):** one approves everything. The oracle knows the truth and blocks exactly the fraud.

## Test worlds

The 20 test seeds are secret. In a test world the fraud rate, the weight of each fraud type and 13 settings of genuine noise each move by up to 30%, drawn from the world's own seed (`sim/variation.py`). F7 and F8 are on.

## What the bank sees

The public table has the payment ID, time, amount, card, device, merchant, network address, email domain, merchant category, city tier, card age in days, age band, channel, and whether the shipping city matches. The hidden table has one true-or-false column for each fact above, joined by payment ID. It is made for the report only, and the loop never passes it on.

`sim/walk.py` hands out the public table one minute at a time, quiet minutes included. These are intentions: a decision may change what happens.

## Known simplifications

- "Shop" payments use a phone wallet, so there are no shared shop terminals. Cash and plain cards at a terminal are out of scope.
- City tier is the customer's home city, also on a trip.
- Age band and city tier change amounts a little, and nothing else. Hostel residents have the same mix of ages as everyone.
- Home addresses never change, although real ones do.
- A card that pays rarely may have a trait that none of its payments show. `make sim-report` gives both rates and flags each one that misses its target.
- All fraud except F6 is online. Victims are picked evenly among the cards that exist.
- A reported card keeps its ID, and its customer goes on using it. In life a new card would have a new number.
- Every approved fraud is reported, even one of ₹1. A genuine payment is never reported by mistake.
- The bank carries the loss of an F6 payment even if the report is overturned.
- A retry repeats the same purchase. Customers do not change device or shop, and never leave the bank for good.
- F8 picks cards by the purchases that were planned at the shop, even if a policy blocked them.
- Fraudsters do not learn across cards, except that they cash out only cards that worked. An attacker never adapts to a policy over weeks.
- F7 and F8 start on a fixed day, so in a world that has them the raw time separates them from genuine payments. The other types are spread over the whole world.
- Attackers do not become more active in festivals, but customers do.
