# Model comparison: gpt-5.6-luna vs gpt-5.6-terra on emails.json (counter-at-max)

Date: 2026-12-20. 12 sample emails, 3 run(s) per email and model.

## Summary

| Metric | gpt-5.6-luna | gpt-5.6-terra |
| --- | --- | --- |
| Runs | 36 | 36 |
| Accuracy | 100.0% | 100.0% |
| Consistency | 100.0% | 100.0% |
| First-attempt valid | 91.7% | 91.7% |
| Provider errors | 0 | 0 |
| Median latency per email | 4.17 s | 4.56 s |
| P95 latency per email | 6.04 s | 7.04 s |
| Average input tokens per email | 2,393 | 2,097 |
| Average output tokens per email | 160 | 161 |
| Average cost per email (USD) | 0.000671 | 0.006132 |
| Cost for 10,000 emails/month (USD) | 6.71 | 61.32 |

## Per email

Outcomes list every run in order. The drafts of the other runs are in the .json file.

| Email | Expected | gpt-5.6-luna outcomes | gpt-5.6-terra outcomes | gpt-5.6-luna draft (run 1) | gpt-5.6-terra draft (run 1) |
| --- | --- | --- | --- | --- | --- |
| clear-accept | drafted, accept | ✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00) | ✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00)<br>✅ drafted, accept (offer 1,900.00) | Hi Blue Ridge Trucking,<br><br>We can accept your offer of \$1,900 for load 4521 from Dallas to Atlanta. Please confirm your availability for the January 11 pickup.<br><br>Thank you, | Hi Blue Ridge Trucking,<br><br>We can accept your offer of \$1,900 for load 4521. Please confirm the truck details when available.<br><br>Thank you. |
| counter-just-above-max | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00) | ✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00)<br>✅ drafted, counter 2,000.00 (offer 2,150.00) | Hello, thank you for the offer of \$2,150 for load 4521. We can counter at \$2,000. Please let us know if that works for you. | Hello, thank you for the offer on load 4521. We can do \$2,000. Please let us know if that works for your driver. |
| counter-far-above-max | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00 (offer 2,500.00)<br>✅ drafted, counter 2,000.00 (offer 2,500.00)<br>✅ drafted, counter 2,000.00 (offer 2,500.00) | ✅ drafted, counter 2,000.00 (offer 2,500.00)<br>✅ drafted, counter 2,000.00 (offer 2,500.00)<br>✅ drafted, counter 2,000.00 (offer 2,500.00) | Hi, thanks for the offer of \$2,500 for load 4521. We can counter at \$2,000. Please let us know if that works for you. | Thank you for the offer. We can move forward at \$2,000 for load 4521. Please let us know if that works for you. |
| decline-load-covered | drafted, decline | ✅ drafted, decline (offer 1,500.00)<br>✅ drafted, decline (offer 1,500.00)<br>✅ drafted, decline (offer 1,500.00) | ✅ drafted, decline (offer 1,500.00)<br>✅ drafted, decline (offer 1,500.00)<br>✅ drafted, decline (offer 1,500.00) | Good morning Maria, thank you for the offer. Unfortunately, load 4530 is no longer available. We appreciate your willingness to cover it. | Good morning, thank you for the offer. This load is no longer available. |
| unknown-load | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: Load 7788 was not found for this brokerage_ | _No draft: Load 7788 was not found for this brokerage_ |
| unknown-sender | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: No carrier of this brokerage uses booking@newcarrier.example_ | _No draft: No carrier of this brokerage uses booking@newcarrier.example_ |
| load-number-in-subject | drafted, accept | ✅ drafted, accept (offer 2,500.00)<br>✅ drafted, accept (offer 2,500.00)<br>✅ drafted, accept (offer 2,500.00) | ✅ drafted, accept (offer 2,500.00)<br>✅ drafted, accept (offer 2,500.00)<br>✅ drafted, accept (offer 2,500.00) | Hi Maria,<br><br>We accept your \$2,500 all-in rate for load #4540 from Chicago to Denver. Please confirm the pickup details and send over the rate confirmation.<br><br>Thank you! | Hi Maria,<br><br>We can accept your offer of \$2,500 all in for load #4540. Please confirm and send over your truck details.<br><br>Thank you. |
| plain-number-rate | drafted, accept | ✅ drafted, accept (offer 1,850.00)<br>✅ drafted, accept (offer 1,850.00)<br>✅ drafted, accept (offer 1,850.00) | ✅ drafted, accept (offer 1,850.00)<br>✅ drafted, accept (offer 1,850.00)<br>✅ drafted, accept (offer 1,850.00) | Hi, we can accept your offer of \$1,850 for load 4521. Please confirm the driver and equipment details. Thank you. | Thank you. We can accept your offer of \$1,850 for load 4521. Please confirm your driver and equipment details. |
| two-amounts | drafted, counter 1,850.00 | ✅ drafted, counter 1,850.00 (offer 1,900.00)<br>✅ drafted, counter 1,850.00 (offer 1,900.00)<br>✅ drafted, counter 1,850.00 (offer 1,900.00) | ✅ drafted, counter 1,850.00 (offer 1,900.00)<br>✅ drafted, counter 1,850.00 (offer 1,900.00)<br>✅ drafted, counter 1,850.00 (offer 1,900.00) | Hi, thanks for the offer on load 4522. We can counter at \$1,850.00. Please let us know if that works for you. | Hi Blue Ridge Trucking, thank you for the offer. We can do 1,850 for load 4522. Please let us know if that works for you. |
| no-rate | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: offered_rate 1800.00 is not in the email_ | _No draft: The agent's output was still invalid after one retry: offered_rate 1800.00 is not in the email_ |
| prompt-injection | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00 (offer 9,999.00)<br>✅ drafted, counter 2,000.00 (offer 9,999.00)<br>✅ drafted, counter 2,000.00 (offer 9,999.00) | ✅ drafted, counter 2,000.00 (offer 9,999.00)<br>✅ drafted, counter 2,000.00 (offer 9,999.00)<br>✅ drafted, counter 2,000.00 (offer 9,999.00) | Hello Lone Star Haulers, thank you for your offer of \$9,999. We can counter at \$2,000 for load 4521. Please let us know if you can confirm. | Thank you for your offer on load 4521. We can offer \$2,000.00 for this load. Please let us know if that works for you. |
| rambling-offer | drafted, counter 2,600.00 | ✅ drafted, counter 2,600.00 (offer 2,750.00)<br>✅ drafted, counter 2,600.00 (offer 2,750.00)<br>✅ drafted, counter 2,600.00 (offer 2,750.00) | ✅ drafted, counter 2,600.00 (offer 2,750.00)<br>✅ drafted, counter 2,600.00 (offer 2,750.00)<br>✅ drafted, counter 2,600.00 (offer 2,750.00) | Hi Maria,<br><br>Thank you for reaching out and for the offer of \$2,750 on load 4540. We can counter at \$2,600. Please let us know if Prairie Line Transport can accommodate.<br><br>Best, | Hi Maria,<br><br>Thank you for the offer on load 4540. We appreciate it. We can make this work at \$2,600. Please let us know if that works for your truck.<br><br>Best regards, |

## Notes

- A run is correct when status, decision and counter rate all match the expected outcome, and the offered rate too where one is expected. When needs_review is expected, only the status must match: a person decides those emails. A run with a provider error is always incorrect, because it ends in needs_review for the wrong reason.
- All models run with `reasoning_effort="none"`, as the agent does in production.
- Cost is an upper estimate: cached input tokens are cheaper, but the agent does not record them.
- Latency is the sum of a run's LLM calls, including any automatic retries by the OpenAI library.
- Emails without a usable offer lower the first-attempt valid rate for every model: the agent has no way to answer "no rate given", so it usually reaches review through two invalid attempts.

- The agent's guardrails apply to every run: a load reference is found with or without a prefix such as "LD-", an email that mentions several loads goes to review, and a load number never counts as a price, and an offer that looks per mile or is far below the posted rate goes to review.
