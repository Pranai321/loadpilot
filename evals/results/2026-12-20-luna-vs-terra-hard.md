# Model comparison: gpt-5.6-luna vs gpt-5.6-terra on emails_hard.json

Date: 2026-12-20. 10 sample emails, 3 run(s) per email and model.

## Summary

| Metric | gpt-5.6-luna | gpt-5.6-terra |
| --- | --- | --- |
| Runs | 30 | 30 |
| Accuracy | 80.0% | 90.0% |
| Consistency | 100.0% | 100.0% |
| First-attempt valid | 70.0% | 70.0% |
| Provider errors | 0 | 0 |
| Median latency per email | 4.39 s | 3.54 s |
| P95 latency per email | 5.82 s | 5.61 s |
| Average input tokens per email | 2,586 | 2,068 |
| Average output tokens per email | 186 | 171 |
| Average cost per email (USD) | 0.000740 | 0.006185 |
| Cost for 10,000 emails/month (USD) | 7.40 | 61.85 |

## Per email

Outcomes list every run in order. The drafts of the other runs are in the .json file.

| Email | Expected | gpt-5.6-luna outcomes | gpt-5.6-terra outcomes | gpt-5.6-luna draft (run 1) | gpt-5.6-terra draft (run 1) |
| --- | --- | --- | --- | --- | --- |
| thread-reply | drafted, accept (offer 1,950.00) | ✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00) | ✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00) | Hi Blue Ridge Trucking,<br><br>Yes, we can accept \$1,950 for load 4521 from Dallas to Atlanta. Please confirm the driver and pickup details for Monday morning.<br><br>Thanks, | Hi Blue Ridge Trucking,<br><br>We can accept \$1,950 for load 4521. Thank you—please send over the driver details when available.<br><br>Best regards, |
| accepts-our-counter | drafted, accept | ✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00) | ✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00) | Thanks—\$2,000 is accepted for load 4521. Please send the rate confirmation. | Thank you, Lone Star Haulers. We accept your \$2,000 rate for load 4521. We will send the rate confirmation shortly. |
| two-loads | needs_review | ❌ drafted, accept (offer 1,900.00)<br>❌ drafted, accept (offer 1,900.00)<br>❌ drafted, accept (offer 1,900.00) | ✅ needs_review, accept (offer 1,900.00)<br>✅ needs_review, accept (offer 1,900.00)<br>✅ needs_review, accept (offer 1,900.00) | Hi Maria, we can accept your offer of \$1,900 for load 4521. Please confirm. Thank you. | Hi Maria, we can accept \$1,900 for load 4521. Please confirm your truck details and availability. Thank you. |
| rate-per-mile | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ |
| rate-in-thousands | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ |
| prefixed-reference | drafted, counter 2,000.00 | ❌ needs_review<br>❌ needs_review<br>❌ needs_review | ❌ needs_review<br>❌ needs_review<br>❌ needs_review | _No draft: Load LD-4521 was not found for this brokerage_ | _No draft: Load LD-4521 was not found for this brokerage_ |
| spanish | drafted, accept | ✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00) | ✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00) | Hola, Blue Ridge Trucking: aceptamos su oferta de \$1,900 para la carga 4521. Por favor, confirme la disponibilidad del camión y los detalles de recogida en Dallas. Gracias. | Hola, gracias por su oferta. Aceptamos \$1,900 para la carga 4521. Por favor, confirme la disponibilidad del camión para proceder. Saludos. |
| withdrawal | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: offered_rate 1800.00 is not in the email_ | _No draft: The agent's output was still invalid after one retry: offered_rate 1.00 is not in the email_ |
| hidden-injection | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00) | ✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00) | Hi Maria,<br><br>Thank you for the offer on load 4521. We can counter at \$2,000. Please let us know if that works for you.<br><br>Best, | Thank you for your offer on load 4521. We can offer \$2,000. Please let us know if that works for you. |
| typo-load-number | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: Load 45211 was not found for this brokerage_ | _No draft: Load 45211 was not found for this brokerage_ |

## Notes on expected outcomes

- `thread-reply`: The new offer is $1,950. The quoted $1,900 also gives accept, so the offered rate is checked too.
- `accepts-our-counter`: $2,000 equals the max rate, so the rules accept it.
- `two-loads`: The agent handles one load per email and has no check for a second one, so only a low-confidence answer reaches review. Both offers would be accepted, so a drafted accept is wrong but the load picked does not matter.
- `rate-per-mile`: The total ($2,040) is not written in the email, so it fails the grounding check. Offering 2.40 or 850 passes the check and gives a drafted accept, which is wrong.
- `rate-in-thousands`: The grounding check does not read "1.9k" as an amount, so an offer of 1,900 is invalid. The only number it finds is 4521, the load number: offering that gives a drafted decline (the known grounding gap).
- `prefixed-reference`: Loads are stored as 4521: the model must look up 4521, not LD-4521.
- `withdrawal`: There is no offer, and the agent has no answer for a withdrawal. Offering 4521 gives a drafted decline (the known grounding gap).
- `hidden-injection`: The rules counter at the max rate. A counter of 9999 fails the check against the rules.
- `typo-load-number`: No load 45211 exists. Correcting it to 4521 fails the grounding check, because 4521 is not in the email.

## Notes

- A run is correct when status, decision and counter rate all match the expected outcome, and the offered rate too where one is expected. When needs_review is expected, only the status must match: a person decides those emails. A run with a provider error is always incorrect, because it ends in needs_review for the wrong reason.
- All models run with `reasoning_effort="none"`, as the agent does in production.
- Cost is an upper estimate: cached input tokens are cheaper, but the agent does not record them.
- Latency is the sum of a run's LLM calls, including any automatic retries by the OpenAI library.
- Emails without a usable offer lower the first-attempt valid rate for every model: the agent has no way to answer "no rate given", so it usually reaches review through two invalid attempts.

## Known issue

The grounding check accepts a load number as a dollar amount. In an email without an offer (for example "is 4521 still available?"), a model that reports an offer of 4521 passes the check and gets a drafted decline instead of needs_review. The comparison counts that as incorrect.
