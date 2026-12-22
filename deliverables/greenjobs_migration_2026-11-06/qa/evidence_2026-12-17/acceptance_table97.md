| Case | Class | Required for 11216ec | Capability | Evidence today | Remaining |
|---|---|---|---|---|---|
| J1-SIGNIN-001 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-002 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-003 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-004 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-005 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-006 | e | production-only | - | none pre-deploy | post-deploy production check |
| J1-SIGNIN-007 | b | required | accounts_signin | runner returns Failed without identity | operator identity on staging-gj (section C) |
| J1-SIGNIN-008 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-009 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-010 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J1-SIGNIN-011 | a | required | accounts_signin | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-SIGNIN-012 | b | required | accounts_signin | runner returns Failed without identity | operator identity on staging-gj (section C) |
| J1-SIGNIN-013 | a | required | worker_config | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-POST-001 | a | required | employer_console | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-POST-002 | a | required | employer_console | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-POST-003 | f | required | employer_console | no runner result | no automated verifier (section F) |
| J1-POST-004 | f | required | employer_console | no runner result | no automated verifier (section F) |
| J1-POST-005 | a | required | employer_console, rendering_sanitisation, validation | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-LIST-001 | a | required | staff_admin | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-LIST-002 | a | required | staff_admin | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-LIST-003 | a | required | routing, staff_admin | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-LIST-004 | a | required | staff_admin | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-COMPANY-001 | f | required | mail | no runner result | no automated verifier (section F) |
| J1-COMPANY-002 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-COMPANY-003 | f | required | staff_admin, validation | no runner result | no automated verifier (section F) |
| J1-COMPANY-004 | d | required | staff_admin | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J1-COMPANY-005 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-COMPANY-006 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-COMPANY-007 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-ACCOUNTS-001 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-ACCOUNTS-002 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-ACCOUNTS-003 | d | required | staff_admin | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J1-ACCOUNTS-004 | d | required | staff_admin | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J1-ACCOUNTS-005 | d | required | staff_admin | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J1-ACCOUNTS-006 | d | required | staff_admin | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J1-ACCOUNTS-007 | b | required | staff_admin | runner returns Failed without identity | operator identity on staging-gj (section C) |
| J1-ACCOUNTS-008 | f | required | staff_admin | no runner result | no automated verifier (section F) |
| J1-PERM-001 | b | required | accounts_signin | runner returns Failed without identity | operator identity on staging-gj (section C) |
| J1-PERM-002 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-PERM-003 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J1-PERM-004 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J2-SIGNIN-001 | e | production-only | - | none pre-deploy | post-deploy production check |
| J2-SIGNIN-002 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J2-SIGNIN-003 | a | required | accounts_signin | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J2-SIGNIN-004 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J2-APPS-001 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J2-APPS-002 | a | required | apply | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J2-JOBS-001 | f | required | employer_console | no runner result | no automated verifier (section F) |
| J2-JOBS-002 | f | required | employer_console | no runner result | no automated verifier (section F) |
| J2-JOBS-003 | a | required | employer_console | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J2-JOBS-004 | d | non-blocking (trend) | - | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J2-JOBS-005 | d | non-blocking (trend) | - | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J2-JOBS-006 | d | non-blocking (trend) | - | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J2-ISOLATION-001 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J2-ISOLATION-002 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J3-PROFILE-001 | e | production-only | - | none pre-deploy | post-deploy production check |
| J3-PROFILE-002 | f | non-blocking (trend) | - | no runner result | no automated verifier (section F) |
| J3-PROFILE-003 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J3-PROFILE-004 | f | required | validation | no runner result | no automated verifier (section F) |
| J3-SEARCH-001 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J3-SEARCH-002 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J3-SEARCH-003 | a | required | public_board, rendering_sanitisation, routing | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J3-SEARCH-004 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J3-ALERTS-001 | f | required | mail | no runner result | no automated verifier (section F) |
| J3-ALERTS-002 | f | required | apply, mail | no runner result | no automated verifier (section F) |
| J3-ALERTS-003 | f | required | mail | no runner result | no automated verifier (section F) |
| J4-ONBOARD-001 | f | required | mail | no runner result | no automated verifier (section F) |
| J4-ONBOARD-002 | f | required | employer_console | no runner result | no automated verifier (section F) |
| J4-ONBOARD-003 | d | non-blocking (trend) | - | NOT-BUILT held | NOT-BUILT: operator decision (section B) or trend rule |
| J4-ONBOARD-004 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J4-NEG-001 | f | required | validation | no runner result | no automated verifier (section F) |
| J4-NEG-002 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J4-NEG-003 | f | required | validation | no runner result | no automated verifier (section F) |
| J4-NEG-004 | f | required | employer_console | no runner result | no automated verifier (section F) |
| J5-REGISTER-001 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J5-REGISTER-002 | f | required | apply | no runner result | no automated verifier (section F) |
| J5-REGISTER-003 | f | required | accounts_signin | no runner result | no automated verifier (section F) |
| J5-NEG-001 | f | required | apply | no runner result | no automated verifier (section F) |
| J5-NEG-002 | f | required | validation | no runner result | no automated verifier (section F) |
| J5-NEG-003 | a | required | apply | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J5-NEG-004 | f | required | apply | no runner result | no automated verifier (section F) |
| J5-NEG-005 | f | required | rendering_sanitisation, validation | no runner result | no automated verifier (section F) |
| J5-NEG-006 | f | required | apply, routing | no runner result | no automated verifier (section F) |
| J6-EMAIL-001 | f | required | mail | no runner result | no automated verifier (section F) |
| J6-EMAIL-002 | f | required | mail | no runner result | no automated verifier (section F) |
| J6-PERF-001 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-PERF-002 | f | required | routing | no runner result | no automated verifier (section F) |
| J6-SEC-001 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-SEC-002 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-UX-001 | a | required | pages_build, rendering_sanitisation, site_assets | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-UX-002 | a | required | pages_build, rendering_sanitisation, site_assets | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-SMOKE-001 | e | production-only | - | none pre-deploy | post-deploy production check |
| J6-SMOKE-002 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-SANITY-001 | a | baseline+required | - | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-SANITY-002 | a | baseline+required | release_tooling | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-REGR-001 | a | required | release_tooling | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
| J6-REGR-002 | a | required | release_tooling | runner exists; not run on 11216ec | run on staging-gj in greenjobs_cd_staging.yml |
