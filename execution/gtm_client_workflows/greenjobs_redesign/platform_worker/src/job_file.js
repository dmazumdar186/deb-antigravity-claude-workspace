// F5 (29 Dec 2026): the optional job description file (PDF or Word) of one job, in the private R2 bucket (binding CVS).
// One object per job under this module's own prefix, at a key made only from a checked job id, so no request can name
// a CV, a logo or any other object. There is no database column: the object itself says whether a job has a file.
import { JOB_ID_RE } from './validate.js';

export const JOB_FILE_PREFIX = 'job-files/';
export const JOB_FILE_MAX_BYTES = 5 * 1024 * 1024;
const TYPES = {
  pdf: { type: 'application/pdf', label: 'PDF' },
  doc: { type: 'application/msword', label: 'Word' },
  docx: { type: 'application/vnd.openxmlformats-officedocument.wordprocessingml.document', label: 'Word' },
};
const HEAD_WAIT_MS = 1000; // a slow store must not hold back the job page

/** 'ie:gj:<uuid>' -> 'job-files/ie/gj/<uuid>'; null for anything that is not a job id. */
export function jobFileKey(id) {
  return typeof id === 'string' && JOB_ID_RE.test(id) ? JOB_FILE_PREFIX + id.split(':').join('/') : null;
}

/** An R2 object (get or head) -> {ext, type, label, size}, or null when it is not one of the three stored types. */
export function describeJobFile(obj) {
  const stored = obj && obj.httpMetadata && obj.httpMetadata.contentType;
  const ext = Object.keys(TYPES).find((k) => TYPES[k].type === stored);
  return ext ? { ext, ...TYPES[ext], size: Number(obj.size) || 0 } : null;
}

/** The file of a job, or null when it has none. Throws when the store does not answer. */
export async function jobFileInfo(env, id) {
  const key = jobFileKey(id);
  return key && env.CVS && typeof env.CVS.head === 'function' ? describeJobFile(await env.CVS.head(key)) : null;
}

/** For the public job page: as jobFileInfo, but a failing or slow store only means "no link", never a failed page. */
export async function jobFileForPage(env, id) {
  let timer;
  try {
    return await Promise.race([jobFileInfo(env, id), new Promise((resolve) => { timer = setTimeout(() => resolve(null), HEAD_WAIT_MS); })]);
  } catch (e) {
    console.error('job file: not read, page shown without the link', e && e.name ? e.name : 'Error');
    return null;
  } finally {
    clearTimeout(timer);
  }
}

/** The name a visitor's browser saves: letters, digits and hyphens of the job title only. */
export function jobFileName(title, ext) {
  const slug = String(title || '').normalize('NFKD').replace(/[\u0300-\u036f]/g, '').toLowerCase()
    .replace(/[^a-z0-9]+/g, '-').slice(0, 60).replace(/^-+|-+$/g, '');
  return `${slug ? `${slug}-` : ''}job-description.${ext}`;
}
