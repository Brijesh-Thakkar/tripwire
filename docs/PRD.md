# PRD: Real-time fraud decision engine

Written 22 December 2026

**Working name: Tripwire.** A production-grade engine that looks at each payment as it happens, computes live features, scores the fraud risk, and approves it, holds it for review or blocks it by comparing costs in rupees. It learns from labels that arrive weeks late, tests new models in shadow, and rolls back a bad one by itself. It must run end to end on free hosting.

## 1. Instructions for the Claude reading this

You are receiving this document in a web chat. Your job is to turn it into a sequence of prompts that the owner will paste into Claude Code, one at a time, to build and deploy the whole system.

**Ask these first, in one message, then start.** Use the default if the owner does not know.

| Question | Default |
| --- | --- |
| Laptop RAM, and does Docker run on it? | 16 GB. With 8 GB, run Kafka tests in GitHub Actions only |
| Kaggle account that can accept the competition rules? | Yes. If not, skip track B (section 3) and say so in the README |
| Is ShelfSense already on the same Render and Cloudflare accounts? | Yes. Free limits are shared, see section 11 |
| Hours a week? | 12 to 15 |

**Rules for the prompts you write**

- **One prompt per milestone step in section 15, in that order.** Split a step if it would change more than about 15 files.
- **Make each prompt self-contained.** Claude Code will not see this chat. Give it the goal, the files to touch, the requirement IDs with their full text, the tests to write, the commands that prove it works, and what not to do.
- **First prompt:** save this document as `docs/PRD.md` and write a short `CLAUDE.md` with the repo rules (section 14), so later prompts can refer to both.
- **Tests come with the code**, never in a later prompt. Every prompt ends with “run the checks and show me the output”.
- **Do not invent numbers.** Savings, model scores and latency come only from code that ran. Until then write “not measured yet”.
- **Look up current docs** before writing config for Kafka, Valkey, XGBoost, Cloudflare, Render, Neon or GitHub Actions. Do not quote library versions from memory: install the latest stable release, then lock it.
- **Never put Kaggle competition rows in a prompt, a chat or a Claude Code session.** Section 3 explains why.
- **Stop at each gate.** If a gate in section 15 fails, write a prompt to diagnose it. Never loosen a gate after seeing the result.
- **Tell the owner what to do by hand** (create accounts, paste secrets, click deploy) in a separate numbered list. Secrets never go into a prompt or a chat.

“MUST” is required for release. “SHOULD” is expected, and may be dropped with a written reason. “STRETCH” comes after release.

### The owner

A student in India preparing for data science and AI internships and placements. They know statistics and classical machine learning from books and are newer to streaming systems and deployment. Explain each step’s purpose in one or two lines so they can defend every choice in an interview.

## 2. Problem and goals

A bank has a fraction of a second to decide on a payment. Fraud is rare, so a model that always says “genuine” looks 99% accurate and is useless. Fraudsters change tactics once they are caught. The true answer arrives days or weeks later, when a customer complains. And a blocked payment never gets a true answer at all, so the engine hides its own mistakes.

The system plays the role of a **card-issuing bank** checking online card payments. In India, almost every domestic digital payment already needs two factors, and [the RBI allows extra checks](https://rbi.org.in/scripts/NotificationUser.aspx?Id=12898&Mode=0) based on location, behaviour, device and history. This engine is that extra check.

| # | Goal | How we know |
| --- | --- | --- |
| 1 | Decide each payment in real time | p99 latency in an open load test on stated hardware |
| 2 | Stop the fraud that costs most, at a fixed false-alarm rate | Share of fraud value stopped, with at most 0.5% of genuine payments blocked or held |
| 3 | Choose approve, review or block by money, not by a score cut-off | Lower total cost than tuned rules and a tuned cut-off, across 20 simulated worlds |
| 4 | Learn correctly from late and missing labels | Training never uses a label before its arrival time. Estimates for blocked payments match the simulator’s truth |
| 5 | Survive bad releases | A broken model is rolled back automatically in tests |
| 6 | Explain every decision | A reason for each one, checked against the model |
| 7 | Ship with no known exploitable weakness | Every release check in section 12 passes |

**Headline results to produce**

1. Net money saved against the tuned baseline at a 0.5% false-alarm rate, in **simulated rupees** and as a percentage, with a 95% confidence interval.
2. Share of fraud **value** caught at the same false-alarm rate on **real** card data (IEEE-CIS), with an interval, as a percentage only.
3. p99 decision latency at 100 payments a second, with the hardware stated.

### Users

- **Visitor** (recruiter or interviewer): understands the result in under a minute, then launches a safe attack scenario and watches the engine respond. No login.
- **Analyst:** works the review queue, sees reasons and linked accounts, and marks cases as fraud or genuine.
- **Admin** (the owner): watches health, model versions and alerts, and can promote or roll back.

### Out of scope

Real payments, real card numbers, real customers, bank integrations, anti-money-laundering reports, identity checks, a mobile app, and any large language model feature.

### What must be said honestly in the product

- The live system runs on **simulated payments**. Nothing on the site is a real person, card or bank.
- **Rupee figures are simulated.** They come from our simulator and stated cost assumptions, never from the Kaggle data. IEEE-CIS amounts are in US dollars and come with no costs, so results there are percentages.
- Fraud is far more common in the simulator than in life, so that tests have enough cases. Say so beside every rate.
- Kafka runs in Docker, in CI and in the nightly run. The public site calls the same scoring code over HTTP and does not host a Kafka broker.
- Do not use the name or logo of any bank, card network or payment app.

## 3. Data: two tracks

One dataset cannot do everything. The real one may not be shown publicly, has no costs and has no label dates. The simulated one has all of these but was made by us. So use both, and always print them side by side.

| | Track A: our simulator | Track B: IEEE-CIS |
| --- | --- | --- |
| What it is | A payment world we generate | 590,540 real online card payments from Vesta, 3.5% fraud |
| Used for | Live system, public demo, streaming, money, late labels, blocked payments, attacks | Checking that the modelling works on real fraud |
| Rupee claims | Yes, labelled “simulated” | **No** |
| Public | Everything: code, data, models, decisions | Code and summary metrics only |
| Licence | Ours. Publish the data as CC BY 4.0 | Kaggle competition rules |

### Track B: what the IEEE-CIS rules allow

The [competition rules](https://www.kaggle.com/competitions/ieee-fraud-detection/rules) control this data. The page needs a browser, so the wording below comes from two public projects that quote it ([one](https://github.com/chathuranga-sudusinghe/fraud-detection-review-capacity/blob/main/docs/dataset.md), [two](https://github.com/SmartMobileHouse/fraud-decision-lab/blob/main/DATA_LICENSES.md)). **The owner must read section 7 of the rules before accepting them.**

- **7A:** use is “for non-commercial purposes only”, including “academic research and education”.
- **7B:** “You agree not to transmit, duplicate, publish, redistribute or otherwise provide or make available the Competition Data to any party not participating in the Competition.”
- The rules, as quoted, do not mention trained models or summary metrics. We publish summary metrics and keep models private. That is our reading, not legal advice.

This rules out the original idea of replaying IEEE-CIS as a public live stream. Requirements:

- **LIC-1 (MUST)** Run track B only inside a **private Kaggle notebook** with internet access off, where the data already sits. Do not download it to the laptop, GitHub, Render or any other service. Do not use the re-uploaded copies on other sites.
- **LIC-2 (MUST)** Claude Code never reads these rows, because that would send them to a third party. It writes and tests the code on a synthetic file with the same column names. The owner pastes the code into Kaggle and copies back only the summary file. Add a deny rule for `data/restricted/` in `.claude/settings.json` as a second safeguard.
- **LIC-3 (MUST)** The notebook’s only output is `ieee_summary.json`: metrics, intervals, and counts for groups of 50 rows or more. No rows, IDs, per-row scores, plots of single points or model files.
- **LIC-4 (MUST)** No model trained on IEEE-CIS is published or served. The site says where the percentage came from and credits Vesta and IEEE-CIS.
- **LIC-5 (MUST)** Keep the project non-commercial while track B results are shown.
- **LIC-6 (MUST)** The fake test file lives at one fixed path, is generated by a script in the repo, and is the only file allowed to have the competition’s column names with rows. CI fails on any other, and on any added file over 5 MB.

### Track B: traps that will silently ruin the result

1. **The label belongs to the customer, not the payment.** The competition host explained in a [forum post](https://www.kaggle.com/competitions/ieee-fraud-detection/discussion/100304), reported by others, that after a chargeback, later payments linked to the same account, email or address were marked as fraud too. A model can score well by recognising a known card. A [student audit](https://github.com/ahnafwolfy007/HALO-Entity-Leakage-Fraud-Detection) (not peer reviewed) saw average precision fall from 0.66 to 0.46 when test cards were removed from training. So report results for **cards seen before** and **new cards** separately.
2. **A random split is cheating.** The same audit got 0.85 with a random split and 0.66 with a time split. Always split by time.
3. **Labels were not known at once.** Payments not reported within about 120 days were called genuine. The file has no label dates, so late-label methods can only be tested on track A.
4. **The `test_*` files have no labels.** Use only the training files and cut your own test period.
5. **Kaggle scores are not a target.** The [winning entry scored 0.9459 AUC](https://developer.nvidia.com/blog/leveraging-machine-learning-to-detect-fraud-tips-to-developing-a-winning-kaggle-solution) on a different test set, using features that need the whole dataset at once. Do not compare with it.
6. **Vesta’s 339 `V` columns are unexplained.** We cannot prove that they use only past data. Report results with and without them.

**Time split for track B.** Order by `TransactionDT` and cut by share of elapsed time: fit 0 to 55%, calibrate 55 to 65%, choose settings 65 to 77%, leave a 3% gap, test on the last 20%. Once choices are frozen, refit on 0 to 65% and calibrate on 65 to 77%. Repeat once with a 30-day gap before the test, because that is closer to real label delay. Score the test period **once per release** and log each use in `docs/test-set-log.md`.

- **DATA-1 (MUST)** Build the card key from `card1`, `addr1` and the account start day (transaction day minus `D1`). Use it to split seen and new cards and to resample whole cards for intervals. Never feed it to the model.
- **DATA-2 (MUST)** Encoders, group averages and imputers are fitted on the fit period only. A test scrambles later rows and confirms earlier features do not change.
- **DATA-3 (SHOULD)** Run the same pipeline on the [Fraud Detection Handbook simulator](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html), a public dataset generator we did not write (1,754,155 payments, 0.84% fraud). Its code is GPL-3.0: run it separately and do not copy it into this repo.

## 4. Track A: the payment simulator

The simulator produces the live stream and knows the truth, including what a blocked payment would have been. That makes money, late labels and exploration testable. Its danger is that we grade our own homework, so SIM-5 to SIM-9 matter as much as the generator.

### World

| Item | Default |
| --- | --- |
| Length | 120 days, about 8,000 payments a day |
| Cards, merchants | 12,000 cards, 1,500 merchants |
| Fraud rate | 0.2% to 0.4% of payments |
| Fields | time, amount in paise, card, device, merchant, network address, email domain (all made-up tokens), merchant category, city tier, card age, customer age band, channel, whether the shipping city matches |
| Label delay | 60% of fraud reported within 5 days, 90% within 30, all by 120. An assumption, varied in tests |

New [RBI rules that apply from 1 January 2027](https://rbi.org.in/Scripts/NotificationUser.aspx?Id=13543&Mode=0) give customers zero liability for third-party breaches reported within five days, and put the burden of proof on the bank. That is why the delay curve is steep at first, and why the bank carries the loss in section 7.

| ID | Fraud type | How it looks |
| --- | --- | --- |
| F1 | Account takeover, new device | Larger amounts within hours |
| F2 | Account takeover, same device | Only behaviour changes |
| F3 | Card testing | Many cards, tiny amounts, one device, seconds apart |
| F4 | Cash-out after testing | A few large payments hours later |
| F5 | Ring | Few devices, many cards, a few colluding merchants, over days |
| F6 | First-party fraud | A real customer denies a real purchase. Nearly impossible to detect |
| F7† | Slow drain | Small regular amounts for weeks |
| F8† | Compromised merchant | Cards used at one shop are misused elsewhere later |

Types marked † appear **only in the test worlds, from day 80**. They show how the engine handles fraud nobody tuned for, and how fast it learns once labels arrive.

**Genuine behaviour must be messy**, or the task is too easy: travel, a new phone, festival spikes, families sharing a device, a hostel sharing one network address, a first large purchase, retries after a decline, and brand-new customers.

**Fraudsters react.** After a decline, an attacker lowers the amount, changes device or merchant, and may give up. After a success, they try more. **Genuine customers react too:** a blocked customer may retry, or leave for another bank card.

- **SIM-1 (MUST)** The same seed gives the same world. Each card, attacker and merchant has its own random stream, so two policies face the same intentions and differ only where a decision changes events.
- **SIM-2 (MUST)** The simulator runs in a **closed loop** for money results: it sends a payment, receives the decision, then reacts. Process one simulated minute at a time. Within a minute, features must still see earlier events.
- **SIM-3 (MUST)** Every rupee is accounted for: total paid = genuine approved + fraud approved, and every other payment is blocked or held. Check at each step.
- **SIM-4 (MUST)** Labels carry `label_known_at`. The learning code can read only labels whose time has passed. The truth table sits in a separate store that only the scorer can open.
- **SIM-5 (MUST)** Write the simulator’s rules and settings in `docs/simulator-spec.md` and freeze them, with a hash, **before** training any model. Later changes need a written reason and a full rerun.
- **SIM-6 (MUST)** Prove that the data does not give itself away. No single raw field may separate fraud from genuine with AUC above 0.80, and a model given only IDs, formats and rounding patterns must score close to chance. The audit in section 3 found that 97.8% of frauds in one popular simulator empty the account exactly, which makes it trivial.
- **SIM-7 (MUST)** Use 6 development worlds and 20 test worlds with different seeds. Commit the test seeds’ hash early. The test worlds also vary fraud rate, attack mix and genuine noise by up to 30%.
- **SIM-8 (MUST)** Every world runs the same way. On days 1 to 60 the tuned rules (D0) decide for everyone, so the training data has the gaps a real bank’s data has. The model then trains on labels that have arrived, and retrains every 14 days. Results cover days 61 to 120. Model settings come only from the development worlds. F7 and F8 start on day 80, after the first training.
- **SIM-9 (MUST)** Report the best possible result (a policy that knows the truth) and the do-nothing result, so every saving has a floor and a ceiling.

## 5. Live features

A burst of card testing can last seconds, so the engine must count the previous payment before it scores the next one.

| Group | Examples | Where it is computed |
| --- | --- | --- |
| Request | amount, hour, category, shipping match, card age | In the request |
| Velocity | count and sum by card, device, merchant and address over 1 min, 10 min, 1 h, 1 day, 7 days | In the request, in Valkey |
| Behaviour | amount against this card’s 30-day habit, new device or merchant for this card, time since last payment | In the request, in Valkey |
| Links | cards per device, devices per card, share of a device’s cards already reported as fraud | Hourly job and in the request |
| Merchant risk | smoothed past fraud rate from **arrived** labels only | Daily job |

- **FEAT-1 (MUST)** Use true sliding windows for cards, devices and addresses, not fixed buckets. [Railgun](https://arxiv.org/pdf/2106.12626) shows that attackers can time payments around the edges of stepped windows.
- **FEAT-2 (MUST)** One atomic Lua script in Valkey reads the counts and records the payment, so two payments at the same instant cannot both see zero. Windows use server time.
- **FEAT-3 (MUST)** The same payment sent twice is counted once and returns the first decision (API-2).
- **FEAT-4 (MUST)** Every feature is declared once in `features.yaml` with its owner, window, default and reason text. An offline version (Polars) and an online version (Valkey) exist. A test replays 50,000 payments through both, and every value must match: counts exactly, sums within 0.01 rupee.
- **FEAT-5 (MUST)** Save the exact feature values used with each decision. Training uses these saved values, so what the model learns from is what it saw.
- **FEAT-6 (MUST)** A missing value is not zero. “No history” and “the store did not answer” are different values.
- **FEAT-7 (MUST)** Bounded memory. Cards, devices and addresses keep at most 500 events each. When a key overflows, use the capped count and set a flag. Merchants are far busier, so they use one-minute counters, which can be off by up to a minute. The offline version applies the same limits. Every key expires. A test sends 10,000 payments from one device and checks memory.
- **FEAT-8 (MUST)** Cap at 80 features. City tier and customer age band are recorded for fairness checks and never used as features.

A ready-made feature store such as Feast is not needed for one model. A registry, two implementations and a parity test teach more and are easier to defend.

## 6. Models

| ID | Model | Status |
| --- | --- | --- |
| M0 | Hand-written rules that add up points, tuned with the same data and effort as the models | Baseline |
| M1 | Logistic regression | Baseline |
| M2 | XGBoost without link features | Baseline, isolates the value of links |
| M3 | XGBoost with link features | **Main model** |
| M4 | Graph neural network (GraphSAGE), trained on a free Kaggle GPU with track A data | SHOULD, challenger |

### Why the graph model is a challenger and not the main model

The first idea was “XGBoost plus a graph model”. The evidence says to test that, not assume it:

- [GADBench](https://arxiv.org/pdf/2306.12251) (NeurIPS 2023) compared 29 models on 10 datasets. Tree models with simple neighbour averages beat the best graph network, by 12.9% average precision in the fully supervised setting.
- A [2026 re-evaluation on Bitcoin fraud](https://arxiv.org/html/2604.19514) found that a graph network did **better with shuffled links** than with real ones. A random forest without links won.
- eBay’s [BRIGHT](https://arxiv.org/pdf/2205.13084) did gain, about 2 points of average precision over LightGBM, by computing neighbour summaries in batch and doing only one step live. That is the design to copy if M4 is built.

Links are still valuable to people: they show an analyst that 14 cards share three devices. So the ring finder below is required either way.

- **ML-1 (MUST)** Handle imbalance by using all fraud and a sample of genuine payments, or weights. **No SMOTE.** If genuine payments are sampled with rate `b`, correct the score before using it as a probability ([Dal Pozzolo et al. 2015](https://ieeexplore.ieee.org/document/7376606)):

```latex
p = \frac{b\,p_s}{b\,p_s - p_s + 1}
```

- **ML-2 (MUST)** Calibrate on a later period than the fit. Compare Platt, isotonic and beta calibration on development worlds. The cost rule in section 7 is only as good as these probabilities, and the tail holds few frauds.
- **ML-3 (MUST)** Report average precision, share of fraud value caught at 0.1%, 0.5% and 1% false alarms, share of frauds caught by type, card precision in the top *k* a day, and calibration by amount band. Never report accuracy.
- **ML-4 (MUST)** Link features use only links seen before the payment, and only fraud labels that had already arrived. Drop hubs (for example, an address shared by a whole hostel) using a fixed limit.
- **ML-5 (MUST) The shuffled-links test.** Retrain M3, and M4 if built, with links randomly rewired but the same number per card. Real links must beat shuffled links, or no claim is made for the graph.
- **ML-6 (MUST) Ring finder.** An hourly job groups cards, devices and merchants that share recent links, after removing hubs, and scores each group. It feeds the analyst’s case view. Report the share of rings found, how much money they had taken by then, and the share of flagged groups that were innocent families or hostels.
- **ML-7 (MUST)** M4 replaces M3 only if it lowers total cost across the test worlds, with an interval that excludes zero, and meets the latency target.
- **ML-8 (MUST)** Use at most 500 trees and depth 6, so scoring and explaining fit the latency budget.
- **ML-9 (SHOULD)** Add monotone constraints where the direction is certain, such as “more cards on this device never lowers risk”. This closes one easy evasion path.

### Learning from late labels

| Method | Rule at training time *T* | Status |
| --- | --- | --- |
| L0 | Treat every payment without a report as genuine | Baseline, and wrong |
| L1 | Use only payments at least 30 days old, plus all reported fraud | Baseline |
| L2 | Train one model on analyst feedback and one on delayed reports, then average | **Main method**, from [Dal Pozzolo et al. 2017](https://boracchi.faculty.polimi.it/docs/2017_FraudsTNNLS.pdf) |
| L3 | Weight recent payments by the chance that fraud would have been reported by now | STRETCH |

- **LAB-1 (MUST)** Keep labels as an append-only history: source, value, time it happened, time we learned it. A label that changes adds a row.
- **LAB-2 (MUST)** A training set is defined by a cut-off time *T* and can be rebuilt exactly. A test moves *T* back and confirms that no later label is present.
- **LAB-3 (MUST)** Analyst feedback covers only payments that looked risky. That is a biased sample, and the 2017 paper found that reweighting did not fix it. Never mix it into the delayed set without a flag.
- **LAB-4 (MUST)** Compare L0, L1 and L2 on the same worlds and report the cost of ignoring the delay.

## 7. Decisions in rupees

For each payment the engine compares the expected cost of three actions. Let *p* be the calibrated fraud probability and *a* the amount in rupees.

```latex
\begin{aligned}
C_{approve} &= p\,(\ell a + h) \\
C_{block} &= (1-p)\,(m a + f) \\
C_{review} &= r + p\,q\,(\ell a + h) + (1-p)\,\big(w\,(m a + f) + d\big) + \lambda
\end{aligned}
```

| Symbol | Meaning | Default, in `config/economics.yaml` |
| --- | --- | --- |
| ℓ | Share of a fraud loss the bank carries | 1.0 |
| h | Handling one fraud claim | ₹300 |
| m | Income lost when a genuine payment is refused, share of amount | 2% |
| f | Annoying a genuine customer: support calls, lost future use | ₹150 |
| r | One analyst review | ₹60 |
| q | Share of frauds the analyst wrongly releases | 10% |
| w | Share of genuine payments the analyst wrongly refuses | 5% |
| d | Making a genuine customer wait | ₹20 |
| λ | Price of a scarce review slot, set by the queue | Starts at 0 |

**These defaults are assumptions, not industry facts.** Say so on the site and test each across a wide range. For scale only: the [government reported](https://bfsi.eletsonline.com/upi-frauds-record-1701-crore-fy27/) 19.45 lakh UPI fraud cases worth ₹1,701 crore for April to November 2026, about ₹8,750 a case. Those are UPI cases, not card payments.

With these numbers, and before adding λ or the false-alarm price below, the cut-off moves with the amount. No single score threshold can do this:

| Amount | Blocking beats approving above *p* = | Review is cheapest for *p* between |
| --- | --- | --- |
| ₹100 | 0.275 | 0.226 and 0.392 |
| ₹500 | 0.167 | 0.118 and 0.340 |
| ₹2,000 | 0.076 | 0.043 and 0.257 |
| ₹10,000 | 0.033 | 0.011 and 0.188 |
| ₹50,000 | 0.022 | 0.003 and 0.166 |

| Policy | Rule |
| --- | --- |
| D0 | Hand-written rules, tuned on development worlds |
| D1 | One score cut-off, tuned for lowest cost on each world’s own data from before the scoring period |
| D2 | Cheapest of approve and block, per payment |
| D3 | Cheapest of all three, with limited review slots and the false-alarm limit. **Main policy** |

The idea comes from [instance-dependent cost-sensitive learning](https://arxiv.org/pdf/2005.02488), and the limited review team from [work on deferring to people](https://arxiv.org/html/2403.06906v3).

- **DEC-1 (MUST)** The false-alarm rate is the share of genuine payments **blocked or held**. Aim for at most 0.5% by adding a price for touching a genuine customer. Set that price, and every cut-off, using only data from before the scoring period. Compare all policies at the same target rate and report the rate each one really had.
- **DEC-2 (MUST)** Review slots are limited (30 a day by default). Raise λ as the queue fills and lower it as it empties. A held payment with no answer in 30 simulated minutes gets the cheaper of approve and block.
- **DEC-3 (MUST)** Hard rules run before the model and are few: card reported stolen, amount above the card’s limit, invalid data. Each has an owner, a reason and an expiry date.
- **DEC-4 (MUST)** All money is stored as whole paise. No floating-point rupees in storage or totals.
- **DEC-5 (MUST)** Costs in results come from what truly happened in the simulator, never from the model’s own *p*.
- **DEC-6 (MUST)** Report savings while varying ℓ (0.5 to 1.0), f (₹50 to ₹1,000), m (1% to 5%), and review slots (0 to 100). Show where the engine **loses** to D0 or D1.
- **DEC-7 (MUST)** Every decision stores its action, *p*, the three costs, policy version, model version, feature values and reasons, so it can be replayed exactly.

### Reasons

- **WHY-1 (MUST)** Compute exact tree contributions (TreeSHAP, built into XGBoost) for every decision. A test checks that they add up to the raw score.
- **WHY-2 (MUST)** Map the top contributions to plain reason text from `features.yaml`, such as “9 payments from this device in 10 minutes”. Show the actual value.
- **WHY-3 (MUST)** Two audiences. Analysts see full reasons. The message meant for a customer is always generic, because exact reasons teach a fraudster what to change. The public demo shows both and explains the difference.
- **WHY-4 (SHOULD)** Report false-alarm rates by city tier, age band and new against old customers, with intervals. Publish any gap above 1.25 times.

## 8. Learning what blocked payments would have done

If the engine blocks a payment, nobody ever learns whether it was fraud. Train only on what was approved and the model slowly goes blind. [Stripe described the fix](https://www.infoq.com/presentations/stripe-ml-models-fraud): let a small random share of would-be blocks through, record the chance used, and weight those cases up.

- **EXP-1 (MUST)** For a payment the policy would block, approve it with probability *e*, from 20% near the boundary down to 1% for near-certain fraud. Store *e* with the decision.
- **EXP-2 (MUST)** Limit the damage: only amounts up to ₹5,000, and stop for the day once exploration has cost 3% of expected daily fraud loss. Estimates then cover **only** payments under that amount and before the stop. State this.
- **EXP-3 (MUST)** One draw per card per day, from a keyed hash. Otherwise an attacker could retry until lucky.
- **EXP-4 (MUST)** Estimate the precision of blocks with inverse-probability weights, and compare it with the simulator’s truth. Intervals resample whole cards.
- **EXP-5 (MUST)** Use the weights in training too, and report the model with and without exploration after 60 days.
- **EXP-6 (MUST)** Turn exploration off for every policy in the headline comparison, and report its cost and benefit separately.
- **EXP-7 (MUST)** Exploration is allowed because the money is simulated. The site must say that a real bank would need sign-off for it.

## 9. Early evidence

A quick prototype was run on 2026-12-22 to test the ideas before writing them down. **It is a feasibility check, not a result to quote.** It used a simpler simulator than section 4: 5 random worlds of about 1 million payments each, with four of the eight fraud types, instant labels, no reaction to decisions and simple calibration.

| Question | Average precision, mean of 5 worlds | What it means |
| --- | --- | --- |
| Live features with links | 0.726 (0.653 to 0.766) | Workable starting point |
| Without link features | 0.719 | Links added little, in line with the papers in section 6 |
| Features 5 minutes late | 0.686 | A short delay hurts a little |
| Features 1 day late | 0.538 | Overnight features lose a lot. This is the case for streaming |

Three findings changed this design:

1. **The per-payment cost rule (D2) did not beat a tuned cut-off (D1).** Both removed about 59% of fraud cost. The difference ranged from -5% to +7% across worlds. Each world had only about 500 frauds in its test period, and the cost rule depends on calibration in that thin tail. So D3 has to earn its place on 20 worlds, and better calibration is a requirement.
2. **Untuned hand rules saved nothing** (-18% to +1%). Beating untuned rules proves nothing, so D0 must be tuned.
3. **The exploration estimate is noisy.** True precision of blocks averaged 0.62 and the estimate 0.60, but one world’s estimate had a standard error of about 0.10. Exploration let through 2% to 3% of fraud value. Pool several weeks before trusting it.

**Speed test.** FastAPI with two workers, Valkey, Kafka and the load generator all shared one 4-core, 16 GB machine. Each request updated windows for four keys, ran 500 trees with 80 features, computed TreeSHAP, and waited for Kafka to confirm.

| Payments a second | p50 | p95 | p99 |
| --- | --- | --- | --- |
| 50 | 10 ms | 15 ms | 19 ms |
| 100 | 10 ms | 17 ms | 22 ms |
| 200 | 10 ms | 17 ms | 38 ms |
| 300 | 22 ms | 471 ms | 1,045 ms, overloaded |

Each worker used about 103 MB, Kafka about 480 MB and Valkey under 20 MB. In a container limited to 0.1 CPU and 512 MB (Render’s free size), without Kafka, the scorer started in 8 seconds, used 68 MB, and answered 3 payments a second with a p50 of 10 ms. The first requests after starting took up to 1.8 seconds. The build adds validation, signing and storage, so expect it to be slower.

## 10. Architecture

```text
                      THE DECISION PATH (answers in milliseconds)
payment --> API: check --> Valkey: read and update windows --> model --> cost rule --> answer
                                                                                |
                                                            confirmed write     v
                      THE LOG (everything else reads from here)          Kafka: decisions
                                                                                |
          +-------------------+--------------------+---------------------+------+
          v                   v                    v                     v
   store in Postgres    shadow scorer       links, rings and       health monitor
                        (new model)         merchant risk          (can trigger rollback)
                                                   |
                                                   +--> back to Valkey

   labels (analyst, customer reports) --> Kafka: labels --> Postgres --> training --> model registry
```

**Kafka is not in front of the decision.** A shop waiting at checkout needs a direct answer, so the API replies itself. Kafka is the permanent record that feeds storage, shadow scoring, links and monitoring. An interviewer will ask about this, so the owner must be able to explain it.

- **STR-1 (MUST)** A decision is answered only after Kafka confirms it (`acks=all`, idempotent producer), or after it is written and flushed to a local spool file when Kafka is slow. A background task sends the spool later. No decision is answered without a record. The spool survives a crash of the program but not the loss of its disk, so say that.
- **STR-2 (MUST)** Topics: `decisions.v1`, `labels.v1`, `model-control.v1`, and one dead-letter topic for each consumer. Partition by card so each card’s events stay in order.
- **STR-3 (MUST)** Consumers may receive an event twice, so each write uses a unique key and repeats change nothing. Commit offsets only after the write. Do not claim “exactly once”; say “at least once, with repeat-safe writes”.
- **STR-4 (MUST)** Events follow versioned schemas in `schemas/`. CI rejects a change that would break an old reader.
- **STR-5 (MUST)** A bad event goes to the dead-letter topic with its reason and never blocks the rest. A command replays it after a fix.
- **STR-6 (MUST)** **Rebuild from the log.** Valkey can be wiped and rebuilt by replaying the last 30 days of events, and gives the same features afterwards. The nightly run does this every time.
- **STR-7 (MUST)** Use the official Kafka image as one broker without ZooKeeper. One broker cannot survive losing its disk. Say so, and describe what three brokers would change.

### When parts fail

| Failure | What the engine does |
| --- | --- |
| Valkey is slow (over 20 ms) or down | Uses a backup model trained without live windows, with lower amount limits |
| Model fails to load or returns a bad number | Uses the tuned rules (D0) |
| Kafka is slow (over 50 ms) or down | Writes to the spool and answers |
| Spool cannot be written | Refuses to decide and returns an error |
| Everything but the API and its disk is down | Approves up to ₹500, holds the rest, and caps the total approved a minute |

- **FAIL-1 (MUST)** Every fallback is marked on the decision and raises an alert. The backup model ships inside the same bundle as the main one. The total deadline for one decision is 150 ms.
- **FAIL-2 (MUST)** Limits get **tighter**, never looser, in fallback. Otherwise an attacker would gain by causing an outage.
- **FAIL-3 (MUST)** Tests stop each part during load and check the table above, that no decision is lost, and that nothing is counted twice.

### API

All routes sit under `/api/v1`. Errors use one format (RFC 9457) with a request ID and no internal details.

| Method and path | Who | Purpose |
| --- | --- | --- |
| POST `/decisions` | Internal service only | Decide one payment |
| POST `/demo/sessions` | Anyone, with bot check | Start a private 1-hour sandbox |
| POST `/demo/scenarios/{name}/run` | Sandbox | Send a prepared attack or genuine story through the engine |
| POST `/demo/attack` | Sandbox | “Beat the engine”: the visitor makes one move as the fraudster |
| GET `/overview`, `/results`, `/monitoring` | Anyone | Headline, results, health |
| GET `/decisions?cursor=`, `/decisions/{id}` | Anyone, simulated data | Recent decisions, full reasons |
| GET `/rings`, `/rings/{id}` | Anyone, simulated data | Linked groups |
| GET `/review-queue`, POST `/cases/{id}/verdict` | Analyst, sandbox copy | Work a case |
| GET `/auth/login`, `/auth/callback`, POST `/auth/logout` | Anyone | GitHub sign-in |
| POST `/admin/models/{id}/promote`, `/admin/rollback` | Admin | Change the live model |
| GET `/admin/audit` | Admin | Audit log |

- **API-1 (MUST)** Unknown fields are rejected. Amounts are whole paise, from 1 paisa to ₹10,00,000. IDs are tokens with a fixed prefix and length.
- **API-2 (MUST)** Each payment has an ID. The same ID with the same content returns the stored decision. The same ID with different content returns 409. Two copies arriving together produce one decision.
- **API-3 (MUST)** The client’s time is kept for information only. Live windows use server time. Only the simulator’s own pipeline mode may set the clock, and that mode cannot be turned on in the public deployment.

### Database tables

`decisions`, `decision_features`, `labels`, `cases`, `rings`, `ring_members`, `merchant_risk`, `model_versions`, `policy_versions`, `rollouts`, `drift_metrics`, `alerts`, `pipeline_runs`, `sim_results`, `users`, `sessions`, `idempotency_keys`, `audit_log`. Use foreign keys, check constraints and indexes that match the queries. Exactly one model is live, enforced by the database.

### Site pages

1. **Overview:** the money result with its interval, simulated and real-data results side by side, and an attack playing back from a recorded run.
2. **Try an attack:** pick a story (card testing, account takeover, a ring, a festival rush of genuine shoppers) and watch each payment, its cost comparison and its reason.
3. **Beat the engine:** the visitor holds a stolen card and has 10 moves to steal as much simulated money as possible.
4. **Decision detail:** the three costs, features, reasons, what the customer would be told, and the final truth once known.
5. **Rings:** a picture of cards, devices and merchants, with the evidence.
6. **Review queue:** cases sorted by money at risk per minute of work.
7. **Models:** live, shadow and retired models, rollouts, rollbacks and drift.
8. **Results and limits:** every table, the assumptions, and where the engine loses.

Every page works on a phone, by keyboard and with a screen reader (WCAG 2.2 AA), never uses colour alone, and has loading, empty, error and stale states.

### Releasing a new model safely

| Step | What happens | Moves on when |
| --- | --- | --- |
| 1. Shadow | The new model scores a copy of every decision from Kafka. It affects nothing. | 7 simulated days, no errors, expected cost no higher on payments with arrived labels |
| 2. Canary | It decides for 5% of cards, then 25%. Cards are chosen by a hash, so each card always gets the same model. | No guard is broken for one simulated day at each level |
| 3. Live | It decides for all. The old model stays loaded for instant return. | |

- **REL-1 (MUST)** **Rollback cannot wait for fraud labels**, because they arrive weeks late. Guards use what is known now: errors, p99 latency, share of fallbacks, approval rate, block rate, shape of the scores, and analyst verdicts.
- **REL-2 (MUST)** Guards are checked continuously, and checking an ordinary test again and again causes false alarms. Use a test built for this, such as those from [Netflix](https://arxiv.org/pdf/2205.14762) or [Johari et al.](https://arxiv.org/pdf/1512.04922).
- **REL-3 (MUST)** In 1,000 canaries of a model against itself, at most 6.4% may roll back. Report how fast planted faults are caught: a feature always zero, scores doubled, 300 ms of added delay, and a flipped label model.
- **REL-4 (MUST)** Rollback switches the live pointer, takes effect within 10 seconds, and is written to the audit log. It works even if the new model’s process has crashed.
- **REL-5 (MUST)** Each model bundle holds the XGBoost model in its own JSON or UBJ format, calibration values, feature list, metrics, data hash and commit. **No pickle or joblib files**, because loading one can run hidden code.
- **REL-6 (MUST)** Publish bundles as GitHub Releases with an [artifact attestation](https://docs.github.com/en/actions/concepts/security/artifact-attestations). Check the attestation and SHA-256 before loading, and refuse on any mismatch.
- **REL-7 (MUST)** Drift checks run daily: population stability index per feature and score, approval rate, missing values, and calibration on labels as they arrive. A breach two days running opens one GitHub issue, without duplicates.

### Speed targets

| Measure | Target |
| --- | --- |
| Decision at 100 payments a second, 10 minutes | p99 at most 50 ms |
| Decision at 200 payments a second, 10 minutes | p99 at most 100 ms |
| Errors, lost decisions, double counts | 0 |
| Public site, read routes, server awake | p95 at most 400 ms |

- **PERF-1 (MUST)** Measure with k6 at a **fixed arrival rate**, on a standard 4-core GitHub runner, and publish hardware, settings and raw output. A test that waits for each answer before sending the next hides queues and flatters the result.
- **PERF-2 (MUST)** Find the breaking point and publish it. When overloaded, refuse quickly with 503 instead of queueing without limit.
- **PERF-3 (MUST)** Never present the load-test number as the speed of the free public site.

## 11. Free hosting

Real Kafka runs where it can run for free: on the laptop, in CI, and in a nightly job. The public site needs no broker.

```text
Browser (React app, no secrets)
   |
   v
Cloudflare Worker  <-- snapshot --  GitHub Actions, nightly:
(only public address,                real Kafka + Valkey + API + consumers
 bot check, signs API calls)         replay one simulated day, test, publish
   |                                      |                |
   | /api/*, signed                       v                v
   v                                  Neon Postgres   GitHub Releases
API on Render (FastAPI) ------------->    ^           (models, event log)
   |                                      |
   +--> Render Key Value (sandbox windows)
```

Limits checked on 2026-12-22. **Check each again before you build.**

| Part | Host | Free limit that shaped the design |
| --- | --- | --- |
| Site and entry point | [Cloudflare Workers](https://developers.cloudflare.com/workers/platform/limits/index.md) | 100,000 requests a day, 10 ms CPU each, files up to 25 MiB |
| Sandbox API | [Render](https://render.com/docs/free) free web service | [0.1 CPU and 512 MB](https://render.com/docs/compute-plans.md), 750 hours a month, sleeps after 15 idle minutes, about a minute to wake |
| Sandbox live windows | Render Key Value, free | [25 MB, 50 connections](https://render.com/pricing.md), one per workspace, wiped on restart |
| Database | [Neon](https://neon.com/faqs/free-plan-limits-and-quotas) | 1 GB and 100 compute-hours a month for each project, sleeps after 5 idle minutes |
| Kafka runs, load tests, training | [GitHub Actions](https://docs.github.com/en/actions/reference/runners/github-hosted-runners), public repo | 4 CPU, 16 GB RAM, 14 GB disk, free |
| Track B | Private Kaggle notebook | Data stays on Kaggle. Check the current session and GPU limits there |

**Shared with ShelfSense:** Render’s 750 hours, 5 GB of bandwidth and single free Key Value store belong to the whole workspace, and Cloudflare’s daily requests to the whole account. Both APIs sleep when idle, so they should fit. Use a separate Neon project.

Rejected options:

- **Aiven’s free Kafka:** many 2026 tutorials suggest it. Aiven [switches it off and deletes its data on 16 January 2027](https://aiven.io/docs/products/kafka/free-tier/create-free-tier-kafka-service).
- **Replacing Kafka in the public site with a fake one:** it would add a second code path only for show.
- **Hugging Face Spaces with Docker:** [needs a paid plan](https://huggingface.co/docs/hub/main/spaces-overview.md).
- **Render’s free Postgres:** it expires after 30 days.
- **Apache Flink:** a strong tool, but its memory needs and learning cost are not justified at this volume. Plain Python consumers are enough.

### Hosting requirements

- **HOST-1 (MUST)** Overview, results, rings and recorded attacks work from snapshot files while the API and database sleep. Pages that need the API show “Waking the server, about a minute” and retry.
- **HOST-2 (MUST)** `/healthz` does not touch the database or Valkey. `/readyz` does, and only the deploy job calls it. No keep-alive pinger.
- **HOST-3 (MUST)** The nightly job is a full test of this software: restore the event log, rebuild Valkey (STR-6), replay one simulated day of about 8,000 payments through real Kafka, run the checks, then publish. GitHub’s terms [forbid unrelated use](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features) of its runners, so visitors must never trigger one.
- **HOST-4 (MUST)** Each nightly step can be rerun safely, using a unique key on `(season, business_day, step)`. If a run fails, the last good snapshot stays live and shows its age. Publishing redeploys the last released site with new data files, never unreleased code. A season is 60 days, then a new world starts.
- **HOST-5 (MUST)** Schedule away from the start of the hour. GitHub [can delay or drop scheduled jobs](https://docs.github.com/en/actions/reference/workflows-and-actions/events-that-trigger-workflows), and stops them after 60 days without repo activity. Allow manual runs and catch up one missed day per run.
- **HOST-6 (MUST)** Neon keeps about 1,500 decisions a day (all fraud, all blocks and holds, and a sample of approvals), plus daily totals for everything. The full log is a compressed file in Releases. Keep two seasons. Alert at 600 MB.
- **HOST-7 (MUST)** The sandbox works after Valkey is wiped: it reloads a small starting world of at most 2,000 cards. Its keys expire after 1 hour.
- **HOST-8 (MUST)** `docker compose up` runs the whole system locally, Kafka included, with a small world and no cloud account.
- **HOST-9 (MUST)** All hosting config is in the repo (`render.yaml`, `wrangler.jsonc`, SQL migrations). CI fails if the API passes 350 MB of memory under load.

### Stack

- **Engine and jobs:** Python, FastAPI, Pydantic in strict mode, XGBoost (CPU package), NumPy, Polars, scikit-learn, `confluent-kafka`, `redis` client, psycopg 3, Alembic, managed with `uv`.
- **Data and streaming:** Apache Kafka, Valkey, Postgres.
- **Web:** React, TypeScript in strict mode, Vite, TanStack Query, and a chart library that works without `unsafe-eval`.
- **Edge:** a small TypeScript Worker.
- **Monitoring:** OpenTelemetry and Prometheus metrics, with Grafana in Docker Compose only.

## 12. Security

Nobody can promise software with zero vulnerabilities. The standard here is stronger than a promise because it can be checked: every control below has a test, scanners block releases, and nothing ships with an open critical or high finding. The checklist covers the [OWASP Top 10:2025](https://top10.owasp.org/2025/0x00_2025-Introduction/) and the OWASP API Security Top 10 (2023).

### What we protect, and from whom

| Threat | Example | Main defence |
| --- | --- | --- |
| Learning the engine’s limits by probing | Sending many payments to find what passes | SEC-1 to SEC-4 |
| Forcing weak decisions | Knocking out Valkey to reach the fallback | FAIL-2, SEC-5 |
| Poisoning what the model learns | Fake “genuine” verdicts on fraud | SEC-6, SEC-7 |
| Real card data by accident | A visitor types a real card number | SEC-8 |
| Acting as someone else | Opening another visitor’s sandbox | SEC-9 to SEC-15 |
| Injection | SQL or script hidden in a case note | SEC-16 to SEC-18 |
| Going around the front door | Calling the Render address directly | SEC-21 |
| Exhausting free limits | A bot running attack stories all day | SEC-19, SEC-20 |
| Stolen credentials | A token committed to the public repo | SEC-24 to SEC-26 |
| Hijacked package, Action or model file | A swapped model | SEC-27 to SEC-31, REL-6 |

### Attacks on the engine itself

- **SEC-1 (MUST)** The caller of `POST /decisions` gets only the action and a generic message. Never the score, costs, reasons or model version. Those go to the log and the analyst’s view.
- **SEC-2 (MUST)** This project publishes its track A models and shows full reasons because they protect only simulated money. A real bank must not. Say so on the site. The exploration key, signing keys and access rules stay secret here too.
- **SEC-3 (MUST)** Run a red-team test in which an attacker who sees only approve or decline gets 500 tries, and changes only what a real fraudster controls: amount, timing, device, merchant, address. Report money stolen for each stolen card, before and after defences. [Earlier work](https://arxiv.org/pdf/2101.08030) got past a real production system this way.
- **SEC-4 (MUST)** Repeated declines on a card, device or address raise its risk and slow further tries. A test confirms that a genuine customer who retries twice is still served.
- **SEC-5 (MUST)** Fallback mode has its own cap on value approved a minute. A test takes Valkey down during an attack and confirms that losses stay under the cap.
- **SEC-6 (MUST)** Sandbox payments, verdicts and labels live under a separate key prefix and separate tables. They can never reach training, metrics or the main feature store. A test tries.
- **SEC-7 (MUST)** Every label records who gave it. Changing more than 20 verdicts at once needs a second person. An alert fires if one analyst’s verdicts differ sharply from later reports.
- **SEC-8 (MUST)** No real card numbers, ever. IDs are made-up tokens. Any text holding 13 to 19 digits that pass the Luhn check is refused and not logged. The demo offers choices, not free text.

### Sign-in and access

- **SEC-9 (MUST)** No passwords. Analysts and the admin sign in with GitHub OAuth, using the authorization code flow with PKCE and a single-use `state`. Request no scopes. Discard GitHub’s token after reading the numeric user ID and login name.
- **SEC-10 (MUST)** Roles are assigned by numeric GitHub ID in the database, never by username. New accounts are viewers.
- **SEC-11 (MUST)** Session IDs are 256-bit random values. Store only their SHA-256 hash. Signed-in sessions end after 30 idle minutes or 8 hours, sandboxes after 1 hour. Issue a new ID at sign-in and delete it on the server at logout.
- **SEC-12 (MUST)** Cookies use the `__Host-` prefix with `HttpOnly`, `Secure`, `SameSite=Lax` and `Path=/`. Never keep tokens in browser storage.
- **SEC-13 (MUST)** Every request that changes data needs a matching `Origin` header and a CSRF token tied to the session.
- **SEC-14 (MUST)** Routes deny by default. A test lists every route and fails if one has no declared access rule. `/decisions` (POST) does not exist in the public deployment.
- **SEC-15 (MUST)** Check ownership on every object, and return 404 for other people’s. Back this up with Postgres row-level security, set inside each transaction because Neon’s pooler [does not keep session settings](https://neon.com/docs/connect/connection-pooling.md). The API’s database role MUST NOT own tables or bypass row security. Admin actions need a sign-in from the last 15 minutes.

### Input, output and limits

- **SEC-16 (MUST)** Strict models with unknown fields rejected, bounds on every number, no NaN or infinity. Case notes are at most 200 characters.
- **SEC-17 (MUST)** SQL is always parameterised. Valkey keys are built only from checked tokens, never from raw input. The Lua script is fixed text in the repo.
- **SEC-18 (MUST)** User text is shown as text only. Lint rules ban `dangerouslySetInnerHTML`, `eval` and `innerHTML`. The server never fetches an address supplied by a user. Redirects accept only a fixed list of internal paths.
- **SEC-19 (MUST)** Two layers of rate limits. The Worker uses [Cloudflare’s rate limiter](https://developers.cloudflare.com/workers/runtime-apis/bindings/rate-limit/), which is approximate. The API enforces exact limits for each client: 60 reads a minute, 6 story runs a minute, 30 game moves a minute, 3 sandboxes an hour and 5 sign-in attempts a minute.
- **SEC-20 (MUST)** Starting a sandbox needs a [Cloudflare Turnstile](https://developers.cloudflare.com/turnstile/plans) check, verified on the server and used once. A story sends at most 60 payments. At most 50 sandboxes are live at once, each with at most 300 keys. A test fills all of them and confirms that memory stays under 20 MB. Bodies are at most 16 KB, database statements at most 3 seconds, requests at most 10 seconds. When a limit is hit, the site shows recorded runs. No payment card is attached to any host, so abuse cannot create a bill.

### Network and browser

- **SEC-21 (MUST)** The Worker signs each forwarded request with HMAC-SHA256 over method, path, query, body hash, client IP, timestamp and a random nonce. The API compares in constant time, and rejects a missing or bad signature, one older than 60 seconds, or a reused nonce. It trusts the client IP only from the signed value. The Worker removes any such headers sent by the browser. `/healthz` is the only exception.
- **SEC-22 (MUST)** Security headers on every response: Content-Security-Policy starting at `default-src 'none'`, with only `'self'` plus Turnstile’s own address, no inline scripts and `frame-ancestors 'none'`; HSTS; `nosniff`; `Referrer-Policy: no-referrer`; a restrictive Permissions-Policy. No other third-party scripts, fonts or analytics. Send no CORS headers. Session responses use `Cache-Control: no-store`.
- **SEC-23 (MUST)** Kafka, Valkey and Postgres never listen on a public address. In Docker Compose they sit on an internal network. Each service has its own login and only the rights it needs: the shadow scorer can read decisions but cannot write them or change the live model. Kafka uses SASL and access lists, and the test suite proves that a wrong login is refused.

### Secrets

- **SEC-24 (MUST)** Secrets live only in each host’s secret store. The repo has `.env.example` with fake values. The app refuses to start if a secret is missing, short or a known example.
- **SEC-25 (MUST)** Separate database roles: `migrator`, `pipeline`, `api`. The API cannot change model versions except through one checked function, or alter past audit entries. Connections require TLS with certificate checks.
- **SEC-26 (MUST)** GitHub secret scanning with push protection is on, and Gitleaks runs before commits and in CI. `docs/runbooks/rotate-secrets.md` gives the steps and is rehearsed once.

### Supply chain

- **SEC-27 (MUST)** Lock files with hashes for Python and Node. CI installs only from them. Dependabot waits 7 days before proposing normal updates, but proposes security fixes at once.
- **SEC-28 (MUST)** Pin every GitHub Action to a full commit hash, and give `GITHUB_TOKEN` read-only rights by default, as [GitHub advises](https://docs.github.com/en/actions/reference/security/secure-use). Do not use `pull_request_target`. Never place untrusted text directly inside a `run` script.
- **SEC-29 (MUST)** Pull request jobs receive no secrets. Deploy and pipeline secrets belong to a protected `production` environment limited to the main branch.
- **SEC-30 (MUST)** Containers use slim base images pinned by digest, run as a non-root user, contain no build tools and write only to `/tmp` and the spool folder.
- **SEC-31 (MUST)** CI scans on every pull request and weekly: CodeQL and Semgrep (code), pip-audit and npm audit (packages), Trivy (container and config), zizmor (workflows). Produce an SBOM for each release.

### Logs and response

- **SEC-32 (MUST)** Structured JSON logs with a request ID. Never log cookies, tokens, signatures or full IP addresses. Store visitor IPs only as a keyed hash, for 7 days at most.
- **SEC-33 (MUST)** The audit log is append-only and covers sign-ins, role changes, verdicts, promotions, rollbacks and refused admin actions.
- **SEC-34 (MUST)** Unexpected errors return a generic message and a request ID. If a **security** check fails to run, refuse the request.
- **SEC-35 (MUST)** Add `SECURITY.md` with a reporting contact, a one-page threat model in `docs/threat-model.md`, and `docs/security-evidence.md`, which links each SEC item to its test or scan.

### Security release gate

Before each release: no open critical or high findings, all SEC tests pass, OWASP ZAP runs against the deployed site, and these attacks are tried and fail:

1. Read or change another visitor’s sandbox.
2. Call an admin route as a visitor, a sandbox and an analyst.
3. Call Render directly, replay a signed request, and forge the client IP.
4. Send SQL and script payloads in every text field.
5. Send a change from another website.
6. Load a model bundle with one changed byte.
7. Get a sandbox verdict into the training data.
8. Retry one card until exploration lets it through.
9. Send the same payment ID with a different amount.

A finding may be accepted only when no fix exists and the code cannot reach it. Record the reason and a review date within 30 days.

## 13. Testing

- **TEST-1 (MUST)** Unit and property tests (Hypothesis) for windows, costs, labels, exploration weights and the review price. At least 90% branch coverage on that code, 80% overall.
- **TEST-2 (MUST)** Time tests: scramble everything after a payment and confirm that its features and decision do not change. Add one deliberately leaky feature and confirm that the test catches it.
- **TEST-3 (MUST)** Known-answer tests: on a tiny world solved by hand, costs, features and estimates match exactly.
- **TEST-4 (MUST)** Parity test between offline and online features (FEAT-4) on every pull request, with 5,000 payments, and 50,000 nightly.
- **TEST-5 (MUST)** Integration tests use real Kafka, Valkey and Postgres in containers. Include duplicates, out-of-order events, a consumer killed mid-batch and a full restart.
- **TEST-6 (MUST)** Concurrency test: 200 payments on one card at the same moment. Every count from 0 to 199 appears exactly once.
- **TEST-7 (MUST)** Failure tests for each row of the fallback table, and the rollback tests in REL-3.
- **TEST-8 (MUST)** API tests generated from the OpenAPI file with Schemathesis, plus one test for each SEC item.
- **TEST-9 (MUST)** Browser tests with Playwright: pages with the API down, a story run, the game, a review verdict, sign-in with a fake provider, phone layout and axe accessibility checks.
- **TEST-10 (MUST)** Pull request checks finish in 12 minutes with a tiny world. Full worlds and training run only on schedule or by hand.

## 14. Repository rules

```text
tripwire/
  sim/          world generator, attackers, customers, scorer
  engine/       features, models, cost rule, reasons, fallbacks
  api/          FastAPI app, migrations
  consumers/    storage, shadow, links and rings, monitor
  learning/     labels, training sets, training, registry
  experiments/  world runs, comparisons, exploration, red team
  ieee/         track B code, tested on fake rows only
  web/          React app
  edge/         Cloudflare Worker
  schemas/      event formats
  config/       features.yaml, economics.yaml, gates, seeds
  tests/        cross-part, failure and security tests
  docs/         PRD, simulator spec, model card, threat model, runbooks, decisions
  .github/      workflows, Dependabot
```

- Public repo, Apache-2.0 for the code, CC BY 4.0 for the simulated data.
- `engine/` and `learning/` must not import `sim/`. A test fails if they do, so the model can never see the truth.
- One branch and pull request per step. The main branch is protected and needs green checks.
- Python uses Ruff and strict type checking. TypeScript uses strict mode and ESLint.
- Seeds, limits and assumptions live in `config/`, not in code.
- Each important choice gets a short decision record in `docs/decisions/`.
- `make check` runs every local check. `make reproduce` rebuilds the results tables for track A.

## 15. Build order and gates

| Milestone | Steps, roughly one prompt each | Gate |
| --- | --- | --- |
| M0 Foundation | Repo, `CLAUDE.md`, tooling. CI with all scanners. Docker Compose with Kafka, Valkey and Postgres. | Checks are green on an empty app |
| M1 Simulator | World and genuine customers. Fraud types. Reactions and labels. Spec, freeze and giveaway tests. | **G1** |
| M2 Thin slice | One payment from API to Valkey, simple score, Kafka, Postgres and a deployed page. | The public link shows a simulated payment decided by the deployed engine |
| M3 Features | Registry. Online windows. Offline version and parity. Links. | **G2** |
| M4 Models | Tuned rules and logistic baseline. XGBoost and calibration. Late labels. Shuffled-links test. | **G3** |
| M5 Money | Cost rule and policies. Closed-loop runner. 20 worlds and sensitivity. Exploration. | **G4** |
| M6 Real data | Track B code on fake rows. Owner runs it on Kaggle. Summary page. | **G5** |
| M7 Streaming | Consumers, dead letters and replays. Spool and fallbacks. Rebuild from log. Load test. | **G6** |
| M8 Safe releases | Registry and signing. Shadow. Canary and guards. Drift. | REL-1 to REL-7 pass |
| M9 Product | Sign-in and sandbox. Stories and the game. Review queue and rings. Other pages. | TEST-9 passes |
| M10 Launch | Nightly job. Red team. Staging and security tests. Production, docs and demo. | **G7, G8** |

### Gates

- **G1 Simulator:** SIM-1 to SIM-9 pass. Fraud is 0.2% to 0.4% of payments. The spec is frozen.
- **G2 Features:** parity, concurrency, time and memory tests pass.
- **G3 Models:** M3 beats M0 and M1 on average precision across the 20 test worlds, with a 95% interval for the difference that excludes zero. Predicted fraud loss is within 10% of actual overall, and within 25% in each of five amount bands, pooled over worlds.
- **G4 Money:** D3 costs less than tuned D0 **and** tuned D1 in the closed loop, with a real false-alarm rate, pooled over worlds, of at most 0.55%. Compare world by world on the same seeds, with a 95% interval that excludes zero. The exploration estimate, pooled over worlds, is within 0.05 of the true precision.
- **G5 Real data:** the XGBoost pipeline beats logistic regression and an amount-only rule on average precision, with an interval from resampling whole cards. Results for seen and new cards are both published. LIC-1 to LIC-6 pass.
- **G6 Platform:** speed targets, zero lost decisions and all failure tests pass.
- **G7 Security:** the release gate in section 12 passes.
- **G8 Operations:** seven nightly runs in a row succeed without help, an automatic rollback is recorded, and a fresh clone reproduces the track A results.

**If a science gate (G3, G4 or G5) still fails after two serious attempts,** ship the best method, even if it is a baseline, and publish the failed result. The prototype suggests that D3 may only tie with D1. “The clever rule tied with a tuned cut-off, and here is why” is a strong interview answer. Never change the gate, and never tune on the test worlds.

**The smallest version worth putting on a resume** is M0 to M5, plus the load test from M7 and the Overview and “Try an attack” pages from M9. It still needs every SEC item that applies to what is deployed.

### If time runs short, cut in this order

All STRETCH items, then the graph network (M4), the Handbook cross-check, “Beat the engine”, monotone constraints, the canary step at 25%, and the drift page. Never cut the closed loop, late labels, tuned baselines, parity test, failure tests, automatic rollback, track B licence rules or security.

## 16. Accounts and secrets the owner sets up by hand

| Account | Needed for | Secrets created |
| --- | --- | --- |
| GitHub | Repo, jobs, releases, sign-in app | OAuth client ID and secret, one pair each for staging and production |
| Neon | Database, with a separate project for staging | One connection string per database role |
| Render | Sandbox API and Key Value | Database string, Valkey address, HMAC key, session, IP-hash and exploration keys |
| Cloudflare | Worker and Turnstile | API token limited to editing Workers, HMAC key, Turnstile secret |
| Kaggle | Track B only | None in the repo. The owner accepts the rules and runs the notebook in the browser |

Use two-factor sign-in wherever it is offered, and attach no payment card.

## 17. Finished means

- [ ] A public link opens to the result in under 3 seconds, even with the API asleep
- [ ] A visitor can launch an attack and see each decision, its three costs and its reason
- [ ] All gates pass, or a failed science gate is published openly
- [ ] README: the problem, architecture picture, results with intervals, how to run it, limits and data credit
- [ ] Track A and track B results side by side, with rupees only on track A and labelled “simulated”
- [ ] Load-test report with hardware, settings and the breaking point
- [ ] A recording of a bad model being rolled back by itself
- [ ] Model card, simulator spec, threat model, security evidence and runbooks (deploy, rollback, Kafka down, rotate secrets, failed nightly run)
- [ ] A 3-minute demo script: a card-testing attack, one decision explained in rupees, a rollback, the weak spots

**Resume lines to fill in with measured numbers only**

- Built a real-time fraud engine on Kafka, Valkey and XGBoost that decides in **__ ms at p99** at 100 payments a second, with zero lost decisions while parts were being killed.
- Cut simulated fraud cost by **__%** (95% CI __ to __) against a tuned baseline at a 0.5% false-alarm rate, across 20 simulated worlds, including two attack types introduced after the model was first trained.
- On 590,540 real card payments, caught **__%** of fraud value at the same false-alarm rate, and reported cards never seen before separately.

### Questions the owner should be able to answer

1. Why is Kafka not in front of the decision?
2. Why is accuracy a useless measure here, and why average precision?
3. How do you train when the truth arrives 30 days late?
4. If you block a payment, how do you ever learn that you were wrong?
5. How can you roll back a bad model before any fraud label arrives?
6. Why did you not just use a graph neural network?
7. What did you find when you separated known cards from new cards?
8. Your rupee savings are simulated. Why should anyone believe them?
9. What happens to a payment if Valkey dies in the middle of it?
10. How would a fraudster attack your engine, and what did your own attack find?

## 18. Known risks

| Risk | Response |
| --- | --- |
| The simulator flatters our model | Frozen spec, hidden fraud types, giveaway tests, real data beside it |
| The cost rule may not beat a tuned cut-off | Better calibration, 20 worlds, and an honest fallback in section 15 |
| Kaggle rules are read differently by others | Private notebook, summary only. The project stands without track B |
| Closed-loop runs are slow | Time the first world in M5. Aim for 30 minutes per world and policy, and split worlds across parallel jobs |
| A free host changes its limits | Standard Docker, Kafka and Postgres. Config in the repo |
| Free Render is too slow for the demo | Recorded runs always work, and stories are capped at 60 payments |
| Too much to build | The smallest version in section 15 |

## 19. Sources

**Data and rules:** [IEEE-CIS competition](https://www.kaggle.com/competitions/ieee-fraud-detection), [Amazon’s Fraud Dataset Benchmark](https://github.com/amazon-science/fraud-dataset-benchmark), [label audit of IEEE-CIS](https://github.com/ahnafwolfy007/HALO-Entity-Leakage-Fraud-Detection) (student project, not peer reviewed), [Fraud Detection Handbook](https://fraud-detection-handbook.github.io/fraud-detection-handbook/Chapter_3_GettingStarted/SimulatedDataset.html).

**Late labels and blocked payments:** [Dal Pozzolo et al. 2017](https://boracchi.faculty.polimi.it/docs/2017_FraudsTNNLS.pdf), [Dal Pozzolo et al. 2015](https://ieeexplore.ieee.org/document/7376606), [Stripe on counterfactual evaluation](https://www.infoq.com/presentations/stripe-ml-models-fraud).

**Costs and review teams:** [Höppner et al. on transfer fraud](https://arxiv.org/pdf/2005.02488), [Alves et al. on deferring under workload limits](https://arxiv.org/html/2403.06906v3).

**Graphs:** [GADBench 2023](https://arxiv.org/pdf/2306.12251), [BRIGHT 2022](https://arxiv.org/pdf/2205.13084), [2026 re-evaluation of graph networks](https://arxiv.org/html/2604.19514), [leakage-safe graph features 2026](https://arxiv.org/html/2603.06632v1).

**Streaming, releases and attacks:** [Railgun](https://arxiv.org/pdf/2106.12626), [Netflix on sequential canary tests](https://arxiv.org/pdf/2205.14762), [Johari et al. on always-valid tests](https://arxiv.org/pdf/1512.04922), [Cartella et al. on attacking fraud models](https://arxiv.org/pdf/2101.08030).

**Indian rules:** [RBI authentication directions](https://rbi.org.in/scripts/NotificationUser.aspx?Id=12898&Mode=0), [RBI customer liability directions for commercial banks](https://rbi.org.in/Scripts/NotificationUser.aspx?Id=13543&Mode=0).

Hosting and security sources are linked where they are used. Most papers were read through a summarising tool, so check a figure in the original before quoting it in an interview.
