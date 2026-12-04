# Step 1: production Access app 52d1469f login methods pinned (4 Dec 2026)

1. before_52d1469f.json: allowed_idps [] (every IdP in the account).
2. after_52d1469f.json: allowed_idps [b6ce61e6 One-time PIN, 6458c713 Cloudflare]; the only other diff is updated_at.
3. Prod login page for https://www.greenjobs.ie/admin/ before (prod_login_before.html) and after (prod_login_after.html):
   both HTTP 200 on misty-sea-a24f.cloudflareaccess.com, both offer the One-time PIN email form and the "Cloudflare" button.
Rollback: PUT before_52d1469f.json's body (allowed_idps []).
