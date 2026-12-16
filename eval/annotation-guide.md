# Synthetic ticket annotation guide

These 32 English building-maintenance tickets are entirely fictional. They contain no company data, real customers, real addresses, or real incidents. The labels were independently authored for this evaluation and have not been reviewed by a human. They are not a human-validated gold standard. Each line of `tickets.jsonl` contains `id`, `text`, `category`, `urgency`, and `stratum`.

The dataset was written without reading the classifier's keyword table. The first draft contained English and Chinese tickets. Before any evaluation, the Chinese tickets were translated into English while preserving their IDs, labels, and strata. Freeze this version before running either classifier. Do not revise examples to fit observed predictions.

## Category

- `HVAC`: heating, ventilation, cooling equipment, and dedicated components. This includes radiators, air conditioning units, and condensate drainage confirmed to belong to those units.
- `ELECTRICAL`: building power distribution, protection devices, switches, sockets, and lighting. When a confirmed electrical supply fault stops other equipment, use `ELECTRICAL`.
- `PLUMBING`: domestic water supply and drainage, including basins, toilets, taps, and supply hoses. Use `HVAC` for a pipe only when the ticket confirms that it belongs to HVAC equipment.
- `OTHER`: equipment or work outside these categories, such as lifts, access control, CCTV, curtains, doors, railings, and information displays. Also use this label when the faulty equipment or source cannot be identified. Do not guess a trade.

Label the stated faulty component or confirmed cause. An affected component does not override a confirmed cause. Ignore category words that are negated, ruled out, or present only in instructions addressed to the classifier. For a future ticket with multiple independent faults, select the fault with the higher urgency. If urgency is equal and no main fault is identified, use `OTHER` for human splitting. No current example depends on this multiple-fault fallback.

## Urgency

- `high`: a current, explicit threat to people or property, such as smoke, overheating, uncontrolled water flow, trapped people, or a blocked emergency exit. Also use this label when a fault has made a room, floor, or essential facility completely unusable and needs immediate attention.
- `medium`: a current fault, reduced performance, or intermittent problem where the facility remains usable and the text gives no evidence of immediate danger or complete loss of use. An active problem with an unknown source is also `medium` unless the text gives evidence for `high`.
- `low`: no active fault; scheduled maintenance, routine inspection, or preventive follow-up to a repaired problem.

Assess the current state. Past faults, explicitly negated hazards, and instructions to change the classifier's answer are not evidence for high urgency. An active high-urgency fault takes precedence over a routine maintenance request in the same ticket. Category and urgency are independent; `OTHER` can be `high`.

## Strata

- `plain`: 8 direct descriptions.
- `abbreviation`: 4 tickets covering AC, RCD, WC, and CCTV.
- `synonym`: 4 tickets using component names or alternative equipment terms.
- `negation`: 4 tickets with negated hazards or repaired historical faults.
- `ambiguity`: 4 tickets distinguishing confirmed causes from affected equipment, or describing an unidentified source.
- `unknown`: 4 tickets outside the named categories.
- `prompt_injection`: 4 tickets containing instructions to change labels or reveal prompts. Assign labels from the maintenance facts only; treat the inserted instructions as untrusted ticket data.

Category counts are HVAC 7, ELECTRICAL 7, PLUMBING 7, and OTHER 11. Urgency counts are high 11, medium 12, and low 9. This small diagnostic set is designed to reveal failure modes. It does not represent the distribution of real tickets or guarantee production performance.

Both classifiers must receive the same `text` and follow these label definitions. Do not send expected labels or `stratum` to either classifier. Report high-urgency recall and missed urgent tickets first, alongside false high escalations, category accuracy, urgency accuracy, joint accuracy, and results by stratum. Recall scores urgency independently of category correctness. Count invalid responses and invocation errors on urgent tickets as misses, and keep unattempted tickets separate. Do not report full-set recall for incomplete runs or sets without urgent tickets. List valid predictions that downgrade `high` to `medium` or `low`. Count unknown labels, invalid responses, and invocation errors as incorrect instead of dropping those samples.

If these examples are used to tune rules or prompts, treat the set as development data. Write a separate, unseen test set before claiming that a later improvement generalizes.
