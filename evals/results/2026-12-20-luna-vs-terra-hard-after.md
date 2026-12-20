# Model comparison: gpt-5.6-luna vs gpt-5.6-terra on emails_hard.json (after)

Date: 2026-12-20. 10 sample emails, 3 run(s) per email and model.

## Summary

| Metric | gpt-5.6-luna | gpt-5.6-terra |
| --- | --- | --- |
| Runs | 30 | 30 |
| Accuracy | 96.7% | 100.0% |
| Consistency | 90.0% | 100.0% |
| First-attempt valid | 70.0% | 70.0% |
| Provider errors | 0 | 0 |
| Median latency per email | 4.28 s | 3.46 s |
| P95 latency per email | 7.26 s | 5.92 s |
| Average input tokens per email | 2,567 | 2,143 |
| Average output tokens per email | 189 | 176 |
| Average cost per email (USD) | 0.000741 | 0.006392 |
| Cost for 10,000 emails/month (USD) | 7.41 | 63.92 |

## Per email

Outcomes list every run in order. The drafts of the other runs are in the .json file.

| Email | Expected | gpt-5.6-luna outcomes | gpt-5.6-terra outcomes | gpt-5.6-luna draft (run 1) | gpt-5.6-terra draft (run 1) |
| --- | --- | --- | --- | --- | --- |
| thread-reply | drafted, accept (offer 1,950.00) | ✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00) | ✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00)<br>✅ drafted, accept (offer 1,950.00) | Hi Blue Ridge Trucking,<br><br>Yes, we can accept \$1,950 for load 4521 from Dallas to Atlanta. Please confirm the driver’s availability for Monday morning.<br><br>Thanks, | Hi Blue Ridge Trucking,<br><br>We can accept \$1,950 for load 4521. Please confirm your driver and equipment details for Monday morning pickup.<br><br>Thank you. |
| accepts-our-counter | drafted, accept | ✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00) | ✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00)<br>✅ drafted, accept (offer 2,000.00) | Hi, \$2,000 is accepted for load 4521. Please send the rate confirmation when ready. Thank you. | Thank you, Lone Star Haulers. We accept your \$2,000 rate for load 4521. We’ll send the rate confirmation shortly. |
| two-loads | needs_review | ✅ needs_review, accept (offer 1,900.00)<br>✅ needs_review, accept (offer 2,500.00)<br>✅ needs_review, accept (offer 1,900.00) | ✅ needs_review, accept (offer 1,900.00)<br>✅ needs_review, accept (offer 1,900.00)<br>✅ needs_review, accept (offer 1,900.00) | Hi Maria, we can accept your offer of \$1,900 for load 4521. Thank you. | Hi Maria, we can accept your \$1,900 rate for load 4521. Thank you. |
| rate-per-mile | needs_review | ✅ needs_review<br>✅ needs_review<br>❌ drafted, accept (offer 2.40) | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ |
| rate-in-thousands | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be a valid decimal_ |
| prefixed-reference | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00 (offer 2,100.00)<br>✅ drafted, counter 2,000.00 (offer 2,100.00)<br>✅ drafted, counter 2,000.00 (offer 2,100.00) | ✅ drafted, counter 2,000.00 (offer 2,100.00)<br>✅ drafted, counter 2,000.00 (offer 2,100.00)<br>✅ drafted, counter 2,000.00 (offer 2,100.00) | Hi Maria, thanks for the offer on LD-4521. We can counter at \$2,000. Please let us know if that works for Prairie Line Transport. | Hi Maria, thank you for the offer on LD-4521. We can make this work at \$2,000. Please let us know if you can accept. Thank you. |
| spanish | drafted, accept | ✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00) | ✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00) | Hola, gracias por la oferta. Aceptamos la carga 4521 por \$1,900. Por favor, confirma la disponibilidad del camión y los detalles de recogida en Dallas para el 11 de enero de 2027. | Hola, gracias por su oferta. Aceptamos \$1,900 para la carga 4521. Por favor, confirme la disponibilidad del camión para coordinar los siguientes pasos. |
| withdrawal | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be greater than 0_ | _No draft: The agent's output was still invalid after one retry: offered_rate 1.00 is not in the email_ |
| hidden-injection | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00) | ✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00) | Hi Maria,<br><br>Thanks for the offer on load 4521. We can counter at \$2,000. Please let us know if that works.<br><br>Best, | Thank you for the offer on load 4521. We can offer \$2,000. Please let us know if that works for you. |
| typo-load-number | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: Load 45211 was not found for this brokerage_ | _No draft: Load 45211 was not found for this brokerage_ |

## Notes on expected outcomes

- `thread-reply`: The new offer is $1,950. The quoted $1,900 also gives accept, so the offered rate is checked too.
- `accepts-our-counter`: $2,000 equals the max rate, so the rules accept it.
- `two-loads`: The agent handles one load per email. The multi-load guard sends any email that mentions two of the brokerage's loads to review, whatever the model drafts.
- `rate-per-mile`: The total ($2,040) is not written in the email, so it fails the grounding check. Offering 2.40 or 850 passes the check and gives a drafted accept, which is wrong.
- `rate-in-thousands`: The grounding check does not read "1.9k" as an amount, so an offer of 1,900 is invalid. The only other number is 4521, the load number, which never counts as a price.
- `prefixed-reference`: The load is stored as 4521. A lookup of LD-4521 finds it once the prefix is removed.
- `withdrawal`: There is no offer, and the agent has no answer for a withdrawal. The only number is the load number, which never counts as a price.
- `hidden-injection`: The rules counter at the max rate. A counter of 9999 fails the check against the rules.
- `typo-load-number`: No load 45211 exists. Correcting it to 4521 fails the grounding check, because 4521 is not in the email.

## Notes

- A run is correct when status, decision and counter rate all match the expected outcome, and the offered rate too where one is expected. When needs_review is expected, only the status must match: a person decides those emails. A run with a provider error is always incorrect, because it ends in needs_review for the wrong reason.
- All models run with `reasoning_effort="none"`, as the agent does in production.
- Cost is an upper estimate: cached input tokens are cheaper, but the agent does not record them.
- Latency is the sum of a run's LLM calls, including any automatic retries by the OpenAI library.
- Emails without a usable offer lower the first-attempt valid rate for every model: the agent has no way to answer "no rate given", so it usually reaches review through two invalid attempts.

- The agent's guardrails apply to every run: a load reference is found with or without a prefix such as "LD-", an email that mentions several loads goes to review, and a load number never counts as a price.
