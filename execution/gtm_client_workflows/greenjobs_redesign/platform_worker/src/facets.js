// Write-time facets for console posts (migration 0002, table job_facets). Staff pick sectors, region,
// job type and workplace from taxonomy.json dropdowns; this module validates the picks against the
// frozen vocabulary and derives the rest with the same rules the static build uses (contract from the
// job type, level from the title, agency from the employer name, salary_label in the site currency).
// Imports and feeds write the same table from the Python classifier; the Worker never classifies on read.

import { TAXONOMY, edition, isAgency, levelOf, placeLocClass, salaryLabel, splitRegions } from './render/lib.js';
import { descriptionHtml, stripTags } from './render/sanitise.js';
import { renderDescription } from './validate.js';
import { JOB_FACETS_UPSERT } from './sql_0003.js';

// The one job_facets upsert (build/d1/upserts_0003.sql job_facets_upsert): console, import route and the Python
// emitters all write through it. The console leaves the classifier columns (source labels, confidence, method) empty.
export const SQL_FACETS_UPSERT = JOB_FACETS_UPSERT;

const SECTOR_NAMES = new Set(TAXONOMY.sectors.map((s) => s.name));
export const MAX_SECTORS = 5; // per job (client, 3 Dec 2026; was 3)
const FACET_SECTORS = 3; // job_facets.sectors_json CHECK (json_array_length <= 3); the whole list is in jobs.sectors_json

/** The sectors of a job. job_facets holds the first three (its CHECK allows no more); a job with four or five keeps
 * the whole list in jobs.sectors_json, written in the same batch. That list is used only when it is a canonical
 * continuation of the stored three, so an imported job's raw source labels are never shown as sectors. */
export function allSectors(facetList, jobList) {
  const more = facetList.length === FACET_SECTORS && jobList.length > FACET_SECTORS && jobList.length <= MAX_SECTORS
    && facetList.every((s, i) => s === jobList[i]) && jobList.every((s) => SECTOR_NAMES.has(s));
  return more ? jobList : facetList;
}
/** What goes in job_facets.sectors_json for a full list. */
export const facetSectors = (list) => list.slice(0, FACET_SECTORS);
export const CONSOLE_TYPES = TAXONOMY.job_types.console;
export const WORKPLACES = Object.keys(TAXONOMY.workplace);
// lib.js TYPE_ALIAS: the job type folds into one contract tag (Home Based -> workplace remote instead).
const TYPE_TO_CONTRACT = { Permanent: 'permanent', Contract: 'contract', 'Fixed-term': 'fixed-term', 'Full-time': 'full-time', 'Part-time': 'part-time', Volunteer: 'volunteer' };

/** The region vocabulary of a site: its map regions plus the nationwide, remote and elsewhere buckets. */
export function regionChoices(site) {
  const ed = edition(site);
  return [...ed.regions, ed.none, ed.remote, ed.elsewhere];
}

export const MAX_REGIONS = 10; // job_facets.regions_json CHECK (json_array_length <= 10)

/** Validate the taxonomy picks. Returns {ok, value:{sectors, region, regions, job_type, workplace}, errors}.
 * Regions: `regions` (a list of 1..10 distinct names from the site's vocabulary) wins when sent; otherwise the
 * single `region` of older clients is used as a one-item list. `region` in the value is always regions[0].
 * GRE-1: the old combined nationwide/remote label is still accepted and stored as one of the two (splitRegions). */
export function validatePicks(input, site) {
  const errors = [];
  const sectors = input.sectors ?? [];
  if (!Array.isArray(sectors) || sectors.length < 1 || sectors.length > MAX_SECTORS || new Set(sectors).size !== sectors.length || !sectors.every((s) => SECTOR_NAMES.has(s))) errors.push('sectors');
  const ed = edition(site);
  const choices = [...regionChoices(site), ed.legacy_none];
  const jobType = input.job_type === undefined || input.job_type === null || input.job_type === '' ? null : input.job_type;
  const workplace = input.workplace === undefined || input.workplace === null || input.workplace === '' ? (jobType === 'Home Based' ? 'remote' : 'unspecified') : input.workplace;
  let region;
  let regions;
  if (input.regions !== undefined && input.regions !== null) {
    const list = input.regions;
    const good = Array.isArray(list) && list.length >= 1 && list.length <= MAX_REGIONS && list.every((r) => typeof r === 'string' && choices.includes(r)) && new Set(list).size === list.length;
    if (!good) errors.push('regions');
    regions = good ? splitRegions(site, list, workplace) : [];
    region = good ? regions[0] : ed.none;
  } else {
    region = input.region === undefined || input.region === null || input.region === '' ? ed.legacy_none : input.region;
    if (!choices.includes(region)) errors.push('region');
    regions = splitRegions(site, [region], workplace);
    region = regions[0];
  }
  if (jobType !== null && !CONSOLE_TYPES.includes(jobType)) errors.push('job_type');
  if (!WORKPLACES.includes(workplace)) errors.push('workplace');
  return { ok: errors.length === 0, value: { sectors, region, regions, job_type: jobType, workplace }, errors };
}

/** loc_class from the staff region pick: a mapped region is the site's own country (NI on the UK board),
 * Remote is remote, the nationwide bucket is remote when the workplace is remote, the elsewhere bucket is international. */
export function locClassFor(site, region, workplace) {
  const ed = edition(site);
  if (region === 'Northern Ireland') return 'ni';
  if (ed.regions.includes(region)) return site;
  if (region === ed.elsewhere) return 'intl';
  return region === ed.remote || workplace === 'remote' ? 'remote' : site;
}

/**
 * Request 4: the location class of a job posted to several regions, independent of the order they were picked in.
 * Northern Ireland plus a GB region is UK (as build_site.loc_class); a home region plus the elsewhere bucket is
 * cross (kept by the "hide abroad-only" toggle, unlike intl); only the elsewhere bucket is intl.
 */
export function locClassForRegions(site, regions, workplace) {
  const list = Array.isArray(regions) ? regions.filter((r) => typeof r === 'string' && r) : [];
  if (!list.length) return locClassFor(site, '', workplace);
  const cls = new Set(list.map((r) => locClassFor(site, r, workplace)));
  const home = cls.has(site) && list.some((r) => edition(site).regions.includes(r) && r !== 'Northern Ireland');
  const ni = cls.has('ni');
  if ((home || ni) && cls.has('intl')) return 'cross';
  if (home) return site;
  if (ni) return 'ni';
  if (cls.has('intl')) return 'intl';
  return cls.has(site) ? site : 'remote'; // only the nationwide and remote buckets are left
}

/** The job_facets row for a console write. job: validated job (title, employer, sal_*, currency, period, sal_text). */
export function consoleFacets(site, job, picks) {
  const contract = picks.job_type && TYPE_TO_CONTRACT[picks.job_type] ? [TYPE_TO_CONTRACT[picks.job_type]] : [];
  const sal = salaryLabel({ sal_min: job.sal_min, sal_max: job.sal_max, cur: job.currency, period: job.period, sal_text: job.sal_text }, edition(site).currency);
  return {
    sectors: picks.sectors, regions: picks.regions && picks.regions.length ? picks.regions : [picks.region], job_type: picks.job_type, workplace: picks.workplace, contract,
    loc_class: placeLocClass(locClassForRegions(site, picks.regions && picks.regions.length ? picks.regions : [picks.region], picks.workplace), job.location), level: levelOf(job.title), is_agency: isAgency(job.employer) ? 1 : 0,
    salary_display: sal || null,
    search_text: stripTags(descriptionHtml(job.description, 'https://greenjobs.invalid/', renderDescription)).slice(0, 1500),
  };
}

export function facetsParams(jobId, f, setBy, ts) {
  return [jobId, JSON.stringify(facetSectors(f.sectors)), JSON.stringify(f.regions), f.job_type, f.workplace,
    JSON.stringify(f.contract), f.loc_class, f.level, f.is_agency, f.salary_display, f.unverified_cur ?? 0, TAXONOMY.version, setBy, ts,
    f.search_text ?? null, JSON.stringify(f.source_sectors ?? []), f.sector_confidence ?? null, f.sector_method ?? null];
}

export function facetsStmt(db, jobId, f, setBy, ts) {
  return db.prepare(SQL_FACETS_UPSERT).bind(...facetsParams(jobId, f, setBy, ts));
}
