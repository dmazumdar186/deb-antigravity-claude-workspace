# Live verification, production release 8c2112cd (2026-12-04T14:42:59Z)
/api/health release: None
GET https://www.greenjobs.ie/assets/logos/Logo_eciu.jpg -> 200 image/jpeg 15702
GET https://www.greenjobs.ie/assets/logos/Logo_elves.jpg -> 200 image/jpeg 21336
GET https://www.greenjobs.co.uk/assets/logos/Logo_eciu.jpg -> 200 image/jpeg 15702
GET https://www.greenjobs.co.uk/assets/logos/Logo_elves.jpg -> 200 image/jpeg 21336
Release worker report: live checks 3a-3c, 3e PASS; 5 employer logos 200 on job pages; name matching tested in the release test suite (ECIU: 'Energy & Climate Intelligence Unit' and variants; ELVES: 'ELVES','Elves'); staging: staff-posted job under 'Energy & Climate Intelligence Unit' showed the logo on job page and list. Evidence commit 07027044.
