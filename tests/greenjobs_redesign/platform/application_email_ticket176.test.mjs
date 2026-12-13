// Client ticket 176 (Rashieda Ely, 10 Dec 2026): the employer's application email carries the previous platform's
// wording and fields ("Old" screenshot): Job Application, the two intro sentences, Job, Job Reference, Date Sent,
// Member's Name, Email, Tel ("NA" when none), then the covering note. No message leaves the test (mocked sender).
import { test } from 'node:test';
import assert from 'node:assert/strict';
import { NOW, applyRequest, makeWorld, seedJob, workerModule } from './helpers.mjs';

const live = () => makeWorld({ DRY_RUN: '0', LIVE_CONFIRM: 'send-applications' });

test('T176: full application renders every field of the old email, in order', async () => {
  const w = await live();
  seedJob(w, { id: 'ie:strat:1', title: 'Senior Ecologist' });
  w.db.sqlite.exec(`INSERT INTO job_strategies_meta (job_id, site, job_ref, no_applications, imported_at)
    VALUES ('ie:strat:1', 'ie', '1510 R-162249', 0, '2026-11-01T09:00:00Z')`);
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1', phone: '+353 1 555 0100', cover_note: 'I have ten years of survey work.' }));
  assert.equal(r.status, 201);
  assert.equal(w.mail.calls.length, 1);
  const p = w.mail.calls[0].payload;
  const { longDate } = await workerModule('mail.js');
  const want = [
    'Job Application',
    '',
    'You have received an application for a job posted on GreenJobs.',
    "Please find the member's CV attached and details of their application below.",
    '',
    'Job: Senior Ecologist',
    'Job Reference: 1510 R-162249',
    `Date Sent: ${longDate(NOW.toISOString())}`,
    "Member's Name: Aoife Byrne",
    'Email: aoife@example.ie',
    'Tel: +353 1 555 0100',
    '',
    'The member left the following covering note:',
    'I have ten years of survey work.',
    '',
    'CV attached.',
  ];
  assert.deepEqual(p.text.split('\n').slice(0, want.length), want);
  assert.match(p.text, /^Application id: ie:apply:/m);
  assert.equal(p.subject, 'Application: Senior Ecologist - Aoife Byrne');
  assert.equal(p.reply_to, 'aoife@example.ie');
  assert.equal(p.html, undefined);
});

test('T176: no phone shows "Tel: NA"; no reference and no note leave no empty label behind', async () => {
  const w = await live();
  seedJob(w, { id: 'ie:strat:1' });
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1' }));
  assert.equal(r.status, 201);
  const t = w.mail.calls[0].payload.text;
  assert.match(t, /^Tel: NA$/m);
  assert.doesNotMatch(t, /Job Reference/);
  assert.doesNotMatch(t, /covering note/);
  assert.match(t, /^Date Sent: \w+day \d{1,2}(st|nd|rd|th) \w+ \d{4}$/m);
  assert.doesNotMatch(t, /undefined|null/);
});

test('T176: longDate matches the old email format, with correct ordinals, and is empty for bad input', async () => {
  const { longDate } = await workerModule('mail.js');
  assert.equal(longDate('2026-11-30T12:00:00Z'), 'Monday 30th November 2026');
  assert.equal(longDate('2026-12-01T00:00:00Z'), 'Tuesday 1st December 2026');
  assert.equal(longDate('2026-12-02T00:00:00Z'), 'Wednesday 2nd December 2026');
  assert.equal(longDate('2026-12-03T00:00:00Z'), 'Thursday 3rd December 2026');
  assert.equal(longDate('2026-12-11T00:00:00Z'), 'Friday 11th December 2026');
  assert.equal(longDate('2026-12-12T00:00:00Z'), 'Saturday 12th December 2026');
  assert.equal(longDate('2026-12-13T00:00:00Z'), 'Sunday 13th December 2026');
  assert.equal(longDate('2026-12-21T00:00:00Z'), 'Monday 21st December 2026');
  assert.equal(longDate('2026-12-22T00:00:00Z'), 'Tuesday 22nd December 2026');
  assert.equal(longDate('2026-12-23T00:00:00Z'), 'Wednesday 23rd December 2026');
  assert.equal(longDate(''), '');
  assert.equal(longDate(null), '');
  assert.equal(longDate('not a date'), '');
});

test('T176: the retry path (job object with id and title only) renders the same fields', async () => {
  const { buildApplicationEmail } = await workerModule('mail.js');
  const p = buildApplicationEmail({ MAIL_FROM: 'GreenJobs <jobs@greenjobs.example>' }, {
    app: { id: 'ie:apply:x', applicant_name: 'A B', applicant_email: 'a@example.ie', phone: null, cover_note: null, routed_to: 'hr@example.ie', submitted_at: '2026-11-30T09:00:00Z', job_ref: 'R-1' },
    job: { id: 'ie:strat:1', title: 'Planner' },
    cv: null,
  });
  assert.match(p.text, /^Job: Planner\nJob Reference: R-1\nDate Sent: Monday 30th November 2026\nMember's Name: A B\nEmail: a@example.ie\nTel: NA$/m);
  assert.match(p.text, /Please find details of their application below\./);
  assert.match(p.text, /No CV uploaded\./);
});
