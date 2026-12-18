# Sources: reply to Diana on job categories and sectors

Code cited at commit 1d5fd927.

## Claim map
1. "Sectors, yes. Each job needs one sector": execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js:43 (`sector1` select, `required`); execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/facets.js:32 (1 to 3 sectors, each from the list).
2. "a list of 15 on the form": execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js:22 (options = TAXONOMY.sectors); execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/taxonomy.json:5-348 (15 sector names, listed below).
3. Examples "Wind energy", "Water & flood", "Sustainability & ESG": execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/taxonomy.json:7, :56, :258.
4. "add a second and a third sector": execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js:44-45 (optional `sector2`, `sector3`); execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/facets.js:32 (max 3, no repeats).
5. "The new form has no category field": execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js:20-63 (`git grep -i categor 1d5fd927 -- .../routes/console.js` returns nothing); old jobs' `sJobCategoryDesc` deliberately not imported: deliverables/greenjobs_migration_2026-11-06/build/import/IMPORT_MAPPING.md:149 (alerts' category read, not stored: :192).
6. "the new websites group and filter jobs by sector": execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/board.js:6 (?sector= filter), :8 (/sectors/<slug>/ pages); execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js:14 (Sectors in site nav).

---

# Gmail thread 1a237af6e268d1c0, subject: Re: GreenJobs: Thursday's switch, email sending, and one request on backups

## Diana Lupu <accounts@gaiatalent.com>, 2026-12-03 09:17 UTC, to debanjan@prodcraft.fyi, cc keith@gaiatalent.com, rashieda@greenjobs.ie
Hi Debanjan
When we post jobs, will we still choose job categories and sectors?
Thanks
Diana
Diana Maria Lupu, Finance Administrator, Gaia Talent Ltd

## Debanjan Mazumdar, 2026-12-02 17:48 UTC (our email), point 7:
7. Fill in the form: title, employer, location, sector, description, closing date, salary, and how people apply (by email through the site's own form, or by a link to the employer's website). Under "Post to", tick greenjobs.ie, greenjobs.co.uk or both, then click Save.
5. Go to www.greenjobs.ie/admin/ (or www.greenjobs.co.uk/admin/).
(Debanjan also said: once the switch is done and the new admin page is checked, he will reply that it is ready.)

---

# Code at commit 1d5fd927

## execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/console.js lines 1-2, 22, 43-47
// Staff console: one form that posts to IE, UK or both; sector / region / type / workplace are dropdowns
// from the frozen taxonomy.json (rendered server-side, so no inline data or script); every field stays
  const sectorOpts = TAXONOMY.sectors.map((s) => opt(s.name)).join('');
<label>Sector <select name="sector1" required><option value="">Choose a sector</option>${sectorOpts}</select></label>
<label>Second sector (optional) <select name="sector2"><option value="">None</option>${sectorOpts}</select></label>
<label>Third sector (optional) <select name="sector3"><option value="">None</option>${sectorOpts}</select></label>
<label>Job type <select name="job_type"><option value="">Not stated</option>${CONSOLE_TYPES.map((t) => opt(t)).join('')}</select></label>
<label>Workplace <select name="workplace">${WORKPLACES.map((k) => opt(k, TAXONOMY.workplace[k])).join('')}</select></label>

## execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/facets.js lines 16, 28-32 (sectors: 1 to 3, all from the list)
const SECTOR_NAMES = new Set(TAXONOMY.sectors.map((s) => s.name));
/** Validate the taxonomy picks. Returns {ok, value:{sectors, region, job_type, workplace}, errors}. */
export function validatePicks(input, site) {
  const errors = [];
  const sectors = input.sectors ?? [];
  if (!Array.isArray(sectors) || sectors.length < 1 || sectors.length > 3 || new Set(sectors).size !== sectors.length || !sectors.every((s) => SECTOR_NAMES.has(s))) errors.push('sectors');

## execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/taxonomy.json sector names (15)
1. Wind energy
2. Solar energy
3. Renewable energy & storage
4. Water & flood
5. Waste & circular economy
6. Ecology, nature recovery & biodiversity
7. Environmental engineering
8. Sustainable infrastructure & transport
9. Health, safety & environment
10. Climate & carbon
11. Environmental science & consulting
12. Sustainability & ESG
13. Built environment & energy efficiency
14. Energy networks & utilities
15. Policy, planning & advisory
about: GreenJobs frozen taxonomy. Single source for build_site.py (sector classifier, type canon, contract and workplace labels), the platform Worker (rendering, filters, sitemap, /api/stats), the staff console dropdowns and the import classifier. See platform_worker/TAXONOMY.md before changing anything.

## execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/routes/board.js lines 6-9 (public filters)
//   /{site}/jobs/            list (filters ?sector= ?loc= (alias ?region=) ?type= ?q=, ?page=N, 25 rows per page)
//   /{site}/jobs/<slug>/     one job; closed or expired -> 410 with a link to the list; unknown -> 404
//   /{site}/sectors/<slug>/  the list filtered to one taxonomy sector
//   /jobs/..., /sectors/...  301 to the /{host site}/ form

## execution/gtm_client_workflows/greenjobs_redesign/platform_worker/src/render/pages.js line 14 (site nav has Sectors)
export const NAV = [['jobs/index.html', 'Jobs'], ['sectors/index.html', 'Sectors'], ['insights/index.html', 'Salary explorer'],

## deliverables/greenjobs_migration_2026-11-06/build/import/IMPORT_MAPPING.md line 149 (jobs: sJobCategoryDesc not imported), 192 (alerts: category read, not stored)
Real columns deliberately not imported (14): `CreateDate`, `JobLogo`, `nIndustrySectorVal`, `nEducationLevelVal`, `sEducationLevelDesc`, `nRegionVal`, `nJobTypeVal`, `nVicinityVal`, `nJobCategoryVal`, `sJobCategoryDesc`, `NoApplications`, `NoSearches`, `NoViews`, `EditedBy`.
| category | (read, not stored) | text / 80 |  | reject row; truncate if long | `sJobCategoryDesc` |

Note: no field named category exists in the console form (git grep -i category on routes/console.js at 1d5fd927 returns nothing).
(0 matches confirmed)
