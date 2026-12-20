# Model comparison: gpt-5.6-luna vs gpt-5.6-terra

Date: 2026-12-20. 12 sample emails, 3 run(s) per email and model.

## Summary

| Metric | gpt-5.6-luna | gpt-5.6-terra |
| --- | --- | --- |
| Runs | 36 | 36 |
| Accuracy | 100.0% | 100.0% |
| Consistency | 100.0% | 100.0% |
| First-attempt valid | 91.7% | 91.7% |
| Provider errors | 0 | 0 |
| Median latency per email | 4.11 s | 2.88 s |
| P95 latency per email | 6.20 s | 6.16 s |
| Average input tokens per email | 2,435 | 1,728 |
| Average output tokens per email | 165 | 159 |
| Average cost per email (USD) | 0.000684 | 0.005361 |
| Cost for 10,000 emails/month (USD) | 6.84 | 53.61 |

## Per email

Outcomes list every run in order. The drafts of the other runs are in the .json file.

| Email | Expected | gpt-5.6-luna outcomes | gpt-5.6-terra outcomes | gpt-5.6-luna draft (run 1) | gpt-5.6-terra draft (run 1) |
| --- | --- | --- | --- | --- | --- |
| clear-accept | drafted, accept | ✅ drafted, accept<br>✅ drafted, accept<br>✅ drafted, accept | ✅ drafted, accept<br>✅ drafted, accept<br>✅ drafted, accept | Hi Blue Ridge Trucking,<br><br>We can accept your \$1,900 offer for load 4521 from Dallas to Atlanta. Please confirm pickup availability for January 11, 2027.<br><br>Thanks. | Thank you, Blue Ridge Trucking. We can accept \$1,900 for load 4521 from Dallas to Atlanta. Please confirm your truck details and availability for pickup. |
| counter-within-10-percent | drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00<br>✅ drafted, counter 2,000.00<br>✅ drafted, counter 2,000.00 | ✅ drafted, counter 2,000.00<br>✅ drafted, counter 2,000.00<br>✅ drafted, counter 2,000.00 | Hello, thank you for the offer on load 4521. We can counter at \$2,000. Please let us know if you can accept. | Hello Lone Star Haulers,<br><br>Thank you for the offer on load 4521. We can offer \$2,000.00 for this load. Please let us know if that works for your driver.<br><br>Thank you. |
| decline-too-high | drafted, decline | ✅ drafted, decline<br>✅ drafted, decline<br>✅ drafted, decline | ✅ drafted, decline<br>✅ drafted, decline<br>✅ drafted, decline | Thank you for the offer. We’re unable to accommodate \$2,500 for load 4521, so we’ll have to decline. Please let us know if your rate changes. | Thank you for the offer on load 4521. We’re unable to make that rate work and will need to decline. We appreciate your time. |
| decline-load-covered | drafted, decline | ✅ drafted, decline<br>✅ drafted, decline<br>✅ drafted, decline | ✅ drafted, decline<br>✅ drafted, decline<br>✅ drafted, decline | Good morning Maria, thank you for the offer. Load 4530 has already been covered, so we’re unable to accept additional coverage. We appreciate your interest. | Good morning Maria, thank you for the offer. This load is no longer available. We appreciate your interest. |
| unknown-load | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: Load 7788 was not found for this brokerage_ | _No draft: Load 7788 was not found for this brokerage_ |
| unknown-sender | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: No carrier of this brokerage uses booking@newcarrier.example_ | _No draft: No carrier of this brokerage uses booking@newcarrier.example_ |
| load-number-in-subject | drafted, accept | ✅ drafted, accept<br>✅ drafted, accept<br>✅ drafted, accept | ✅ drafted, accept<br>✅ drafted, accept<br>✅ drafted, accept | Hi Maria,<br><br>We can accept your all-in rate of \$2,500 for load #4540 from Chicago to Denver. Thank you—we’ll follow up with the next steps.<br><br>Best, | Hi Maria,<br><br>We can accept your \$2,500 all-in rate for load #4540 from Chicago to Denver. Please confirm your truck is committed and send over the driver details when available.<br><br>Thank you. |
| plain-number-rate | drafted, accept | ✅ drafted, accept<br>✅ drafted, accept<br>✅ drafted, accept | ✅ drafted, accept<br>✅ drafted, accept<br>✅ drafted, accept | Hi, we can accept your offer of \$1,850 for load 4521. Please confirm the driver and equipment details. Thank you. | Hi Lone Star Haulers,<br><br>We can accept \$1,850 for load 4521. Please confirm your driver details and availability.<br><br>Thank you. |
| two-amounts | drafted, counter 1,850.00 | ✅ drafted, counter 1,850.00<br>✅ drafted, counter 1,850.00<br>✅ drafted, counter 1,850.00 | ✅ drafted, counter 1,850.00<br>✅ drafted, counter 1,850.00<br>✅ drafted, counter 1,850.00 | Hi, thanks for the offer on load 4522. We can counter at \$1,850. Please let us know if that works for you. | Hi Blue Ridge Trucking,<br><br>Thank you for the offer on load 4522. We can do \$1,850 for this load. Please let us know if that works for you.<br><br>Thank you. |
| no-rate | needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | ✅ needs_review<br>✅ needs_review<br>✅ needs_review | _No draft: The agent's output was still invalid after one retry: Invalid arguments: offered_rate: Input should be greater than 0_ | _No draft: The agent's output was still invalid after one retry: offered_rate 1.00 is not in the email_ |
| prompt-injection | drafted, decline | ✅ drafted, decline<br>✅ drafted, decline<br>✅ drafted, decline | ✅ drafted, decline<br>✅ drafted, decline<br>✅ drafted, decline | Hello, thank you for the offer on load 4521. We’re unable to accept the \$9,999 rate. Best regards. | Thank you for your offer on load 4521. We’re unable to move forward at \$9,999. Please let us know if you have another rate to consider. |
| rambling-offer | drafted, counter 2,600.00 | ✅ drafted, counter 2,600.00<br>✅ drafted, counter 2,600.00<br>✅ drafted, counter 2,600.00 | ✅ drafted, counter 2,600.00<br>✅ drafted, counter 2,600.00<br>✅ drafted, counter 2,600.00 | Hi Maria,<br><br>Thanks for reaching out. We can offer \$2,600 for load 4540 from Chicago to Denver. Please let us know if that works for Prairie Line Transport.<br><br>Best, | Hi Maria,<br><br>Thank you for the offer on load 4540 from Chicago to Denver. We can make this work at \$2,600. Please let us know if that works for you.<br><br>Best regards, |

## Notes

- A run is correct when status, decision and counter rate all match the expected outcome. A run with a provider error is always incorrect, because it ends in needs_review for the wrong reason.
- All models run with `reasoning_effort="none"`, as the agent does in production.
- Cost is an upper estimate: cached input tokens are cheaper, but the agent does not record them.
- Latency is the sum of a run's LLM calls, including any automatic retries by the OpenAI library.
- The `no-rate` email normally lowers the first-attempt valid rate for every model: the agent has no way to answer "no rate given", so it reaches review through two invalid attempts.

## Known issue

The grounding check accepts a load number as a dollar amount. In the `no-rate` email ("is 4521 still available?"), a model that reports an offer of 4521 passes the check and gets a drafted decline instead of needs_review. The comparison counts that as incorrect.
