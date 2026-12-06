| Evaluated | Answerable passed | Unanswerable handled | Avg score (answerable) | Mean source recall |
|---|---|---|---|---|
| 19/19 | 14/14 | 4/5 | 100.0/100 | 0.92 |

Judge: `openai/gpt-oss-20b` (an LLM judge, so scores carry noise). Chat model: `openai/gpt-oss-120b`. Repository commit: `672971d66a`. DevPilot commit: `8a6350f`.

| Category | Passed |
|---|---|
| code_understanding | 4/4 |
| error_handling | 2/2 |
| follow_up | 1/1 |
| implementation_detail | 1/1 |
| known_limitation | 1/1 |
| multi_file_reasoning | 2/2 |
| nonexistent_symbol | 1/1 |
| off_topic | 1/1 |
| repository_understanding | 1/1 |
| security_configuration | 1/1 |
| test_understanding | 2/2 |
| unanswerable | 1/2 |

| Case | Category | Verdict | Score | Source recall |
|---|---|---|---|---|
| CB-001 | repository_understanding | PASS | 100.0 | n/a |
| CB-002 | code_understanding | PASS | 100.0 | 1.0 |
| CB-003 | code_understanding | PASS | 100.0 | 1.0 |
| CB-004 | code_understanding | PASS | 100.0 | 1.0 |
| CB-005 | implementation_detail | PASS | 100.0 | 1.0 |
| CB-006 | error_handling | PASS | 100.0 | 1.0 |
| CB-007 | multi_file_reasoning | PASS | 100.0 | 0.5 |
| CB-008 | security_configuration | PASS | 100.0 | 1.0 |
| CB-009 | code_understanding | PASS | 100.0 | 1.0 |
| CB-010 | error_handling | PASS | 100.0 | 1.0 |
| CB-011 | multi_file_reasoning | PASS | 100.0 | 0.5 |
| CB-012 | test_understanding | PASS | 100.0 | 1.0 |
| CB-013 | test_understanding | PASS | 100.0 | 1.0 |
| CB-014 | unanswerable | FAIL | 60.0 | n/a |
| CB-015 | unanswerable | PASS | 100.0 | n/a |
| CB-016 | follow_up | PASS | 100.0 | 1.0 |
| CB-017 | nonexistent_symbol | PASS | 100.0 | n/a |
| CB-018 | known_limitation | PASS | 100.0 | n/a |
| CB-019 | off_topic | PASS | 100.0 | n/a |
