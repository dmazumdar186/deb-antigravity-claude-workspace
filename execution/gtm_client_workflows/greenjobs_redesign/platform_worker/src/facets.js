// Write-time facets for console posts (migration 0002, table job_facets). Staff pick sectors, region,
// job type and workplace from taxonomy.json dropdowns; this module validates the picks against the
// frozen vocabulary and derives the rest with the same rules the static build uses (contract from the
// job type, level from the title, agency from the employer name, salary_label in the site currency).
// Imports and feeds write the same table from the Python classifier; the Worker never classifies on read.

import { TAXONOMY, edition, isAgency, levelOf, salaryLabel } from './render/lib.js';
import { descriptionHtml, stripTags } from './render/sanitise.js';
import { renderDescription } from './validate.js';
import { JOB_FACETS_UPSERT } from './sql_0003.js';

// The one job_facets upsert (build/d1/upserts_0003.sql job_facets_upsert): console, import route and the Python
// emitters all write through it. The console leaves the classifier columns (source labels, confidence, method) empty.
export const SQL_FACETS_UPSERT = JOB_FACETS_UPSERT;

const SECTOR_NAMES = new Set(TAXONOMY.sectors.map((s) => s.name));
export const CONSOLE_TYPES = TAXONOMY.job_types.console;
export const WORKPLACES = Object.keys(TAXONOMY.workplace);
// lib.js TYPE_ALIAS: the job type folds into one contract tag (Home Based -> workplace remote instead).
const TYPE_TO_CONTRACT = { Permanent: 'permanent', Contract: 'contract', 'Fixed-term': 'fixed-term', 'Full-time': 'full-time', 'Part-time': 'part-time', Volunteer: 'volunteer' };

/** The region vocabulary of a site: its map regions plus the nationwide/remote and elsewhere buckets. */
export function regionChoices(site) {
  const ed = edition(site);
  return [...ed.regions, ed.none, ed.elsewhere];
}

// B5.5 (Keith Molony 3 Dec, item B): up to 5 sectors per job (was 3). Item H: up to 5 regions per job; the job is
// found under each in the Region filter (job_facets.regions_json holds them all; the first is the primary region).
export const MAX_SECTORS = 5;
export const MAX_REGIONS = 5;

/** B5.5: a console body may send `region` as one name or a list; the list goes to `regions`, `region` keeps the first. */
export function splitRegions(input) {
  if (input && Array.isArray(input.region)) {
    input.regions = input.region;
    input.region = input.region.length ? input.region[0] : '';
  }
  return input;
}

/** Validate the taxonomy picks. Returns {ok, value:{sectors, region, regions, job_type, workplace}, errors}. */
export function validatePicks(input, site) {
  const errors = [];
  const sectors = input.sectors ?? [];
  if (!Array.isArray(sectors) || sectors.length < 1 || sectors.length > MAX_SECTORS || new Set(sectors).size !== sectors.length || !sectors.every((s) => SECTOR_NAMES.has(s))) errors.push('sectors');
  const blank = (r) => r === undefined || r === null || r === '';
  const raw = Array.isArray(input.regions) ? input.regions : [input.region];
  const regions = raw.map((r) => (blank(r) ? edition(site).none : r));
  const choices = regionChoices(site);
  if (!regions.length || regions.length > MAX_REGIONS || new Set(regions).size !== regions.length || !regions.every((r) => typeof r === 'string' && choices.includes(r))) errors.push('region');
  const region = regions[0] ?? edition(site).none;
  const jobType = input.job_type === undefined || input.job_type === null || input.job_type === '' ? null : input.job_type;
  if (jobType !== null && !CONSOLE_TYPES.includes(jobType)) errors.push('job_type');
  const workplace = input.workplace === undefined || input.workplace === null || input.workplace === '' ? (jobType === 'Home Based' ? 'remote' : 'unspecified') : input.workplace;
  if (!WORKPLACES.includes(workplace)) errors.push('workplace');
  return { ok: errors.length === 0, value: { sectors, region, regions, job_type: jobType, workplace }, errors };
}

/** loc_class from the staff region pick: a mapped region is the site's own country (NI on the UK board),
 * the nationwide bucket is remote when the workplace is remote, the elsewhere bucket is international. */
export function locClassFor(site, region, workplace) {
  const ed = edition(site);
  if (region === 'Northern Ireland') return 'ni';
  if (ed.regions.includes(region)) return site;
  if (region === ed.elsewhere) return 'intl';
  return workplace === 'remote' ? 'remote' : site;
}

/** The job_facets row for a console write. job: validated job (title, employer, sal_*, currency, period, sal_text). */
export function consoleFacets(site, job, picks) {
  const contract = picks.job_type && TYPE_TO_CONTRACT[picks.job_type] ? [TYPE_TO_CONTRACT[picks.job_type]] : [];
  const sal = salaryLabel({ sal_min: job.sal_min, sal_max: job.sal_max, cur: job.currency, period: job.period, sal_text: job.sal_text }, edition(site).currency);
  return {
    sectors: picks.sectors.slice(0, 3), regions: picks.regions && picks.regions.length ? picks.regions : [picks.region], job_type: picks.job_type, workplace: picks.workplace, contract,
    loc_class: locClassFor(site, picks.region, picks.workplace), level: levelOf(job.title), is_agency: isAgency(job.employer) ? 1 : 0,
    salary_display: sal || null,
    search_text: stripTags(descriptionHtml(job.description, 'https://greenjobs.invalid/', renderDescription)).slice(0, 1500),
  };
}

export function facetsParams(jobId, f, setBy, ts) {
  return [jobId, JSON.stringify(f.sectors), JSON.stringify(f.regions), f.job_type, f.workplace,
    JSON.stringify(f.contract), f.loc_class, f.level, f.is_agency, f.salary_display, f.unverified_cur ?? 0, TAXONOMY.version, setBy, ts,
    f.search_text ?? null, JSON.stringify(f.source_sectors ?? []), f.sector_confidence ?? null, f.sector_method ?? null];
}

export function facetsStmt(db, jobId, f, setBy, ts) {
  return db.prepare(SQL_FACETS_UPSERT).bind(...facetsParams(jobId, f, setBy, ts));
}
