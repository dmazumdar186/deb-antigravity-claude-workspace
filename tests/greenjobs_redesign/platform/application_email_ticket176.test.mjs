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
    'Dear Recruitment Team,',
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
  // Operator brief 13 Dec 2026 (request 3): formatted HTML plus the plain-text alternative, CV attached.
  assert.equal(typeof p.html, 'string');
  assert.equal(p.attachments.length, 1);
  assert.match(p.attachments[0].filename, /^cv\./);
  assert.ok(p.attachments[0].content.length > 0);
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

test('T176 HTML: bold-label table in the old order, greeting, site link, mailto, note and CV line', async () => {
  const w = await live();
  seedJob(w, { id: 'ie:strat:1', title: 'Senior Ecologist' });
  w.db.sqlite.exec(`INSERT INTO job_strategies_meta (job_id, site, job_ref, no_applications, imported_at)
    VALUES ('ie:strat:1', 'ie', '1510 R-162249', 0, '2026-11-01T09:00:00Z')`);
  const r = await w.fetch(applyRequest({ job_id: 'ie:strat:1', phone: '+353 1 555 0100', cover_note: 'I have ten years of survey work.' }));
  assert.equal(r.status, 201);
  const h = w.mail.calls[0].payload.html;
  assert.match(h, /<h1[^>]*>Job Application<\/h1>/);
  assert.match(h, /Dear Recruitment Team,/);
  assert.match(h, /posted on <a href="https:\/\/www\.greenjobs\.ie">GreenJobs<\/a>\./);
  const labels = [...h.matchAll(/font-weight:bold;white-space:nowrap;">([^<]+):<\/td>/g)].map((m) => m[1]);
  assert.deepEqual(labels, ['Job', 'Job Reference', 'Date Sent', 'Member&#39;s Name', 'Email', 'Tel']);
  assert.match(h, /<a href="mailto:aoife@example\.ie">aoife@example\.ie<\/a>/);
  assert.match(h, /The member left the following covering note:/);
  assert.match(h, /I have ten years of survey work\./);
  assert.match(h, />CV attached\.</);
  assert.doesNotMatch(h, /undefined|null/);
});

test('T176 HTML: hostile name, note and title are escaped; no raw markup reaches the email', async () => {
  const { buildApplicationEmail } = await workerModule('mail.js');
  const evil = '<script>alert(1)</script>"&\'';
  const p = buildApplicationEmail({ MAIL_FROM: 'GreenJobs <jobs@greenjobs.example>' }, {
    app: { id: 'uk:apply:x', applicant_name: evil, applicant_email: 'a@example.co.uk', phone: '<b>1</b>', cover_note: `${evil}\nline 2`, routed_to: 'hr@example.co.uk', submitted_at: '2026-11-30T09:00:00Z', job_ref: '<i>R</i>' },
    job: { id: 'uk:strat:1', site: 'uk', title: '<img src=x onerror=alert(1)>' },
    cv: null,
  });
  assert.doesNotMatch(p.html, /<script|<img|<b>1|<i>R/);
  assert.match(p.html, /&lt;script&gt;alert\(1\)&lt;\/script&gt;&quot;&amp;&#39;/);
  assert.match(p.html, /href="https:\/\/www\.greenjobs\.co\.uk"/);
  assert.match(p.text, /^Member's Name: <script>alert\(1\)<\/script>"&'$/m, 'plain text keeps the raw value');
});

test('T176 HTML: missing CV, reference, phone and note give clean defaults and no attachment', async () => {
  const { buildApplicationEmail } = await workerModule('mail.js');
  const p = buildApplicationEmail({ MAIL_FROM: 'GreenJobs <jobs@greenjobs.example>' }, {
    app: { id: 'ie:apply:y', applicant_name: 'A B', applicant_email: 'a@example.ie', phone: '', cover_note: '', routed_to: 'hr@example.ie', submitted_at: null, job_ref: null },
    job: { id: 'ie:strat:1', title: 'Planner' },
    cv: null,
  });
  assert.equal(p.attachments, undefined);
  for (const body of [p.text, p.html]) {
    assert.doesNotMatch(body, /Job Reference|Date Sent|covering note|undefined|null/);
    assert.match(body, /No CV uploaded\./);
    assert.match(body, /Please find details of their application below\./);
    assert.match(body, /Dear Recruitment Team,/);
  }
  assert.match(p.text, /^Tel: NA$/m);
  assert.match(p.html, /Tel:<\/td><td[^>]*>NA<\/td>/);
  assert.match(p.html, /href="https:\/\/www\.greenjobs\.ie"/, 'site taken from the application id when the job has none');
});
