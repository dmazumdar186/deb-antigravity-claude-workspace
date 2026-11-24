#!/usr/bin/env node
// Builds the four 2-page PDF guides into assets/guides/ via Playwright page.pdf.
// usage: node build/guides.mjs   (needs Playwright; see ../qa/pw.mjs)
import { writeFileSync, mkdirSync, readFileSync } from 'node:fs';
import { join, dirname, resolve } from 'node:path';
import { fileURLToPath, pathToFileURL } from 'node:url';
const ROOT = resolve(dirname(fileURLToPath(import.meta.url)), '..');
const { chromium } = await import(pathToFileURL(resolve(ROOT, '..', 'qa', 'pw.mjs')).href);
const OUT = join(ROOT, 'assets', 'guides'); mkdirSync(OUT, { recursive: true });
const logo = 'data:image/png;base64,' + readFileSync(join(ROOT, 'assets', 'img', 'brand', 'logo-h128.png')).toString('base64');
const DATE = '24 November 2026';

const css = `@page{size:A4;margin:16mm 16mm 18mm}
body{font:10.5pt/1.5 "Manrope","Segoe UI",Arial,sans-serif;color:#333;margin:0}
h1{font:600 22pt/1.15 Georgia,"Times New Roman",serif;color:#13275A;margin:6mm 0 3mm}
h2{font:600 13pt/1.2 Georgia,serif;color:#13275A;margin:6mm 0 2mm;border-bottom:1.5px solid #D49A3A;padding-bottom:1mm}
p{margin:0 0 2.5mm} ul{margin:0 0 3mm;padding-left:5mm} li{margin-bottom:1.4mm}
.top{display:flex;justify-content:space-between;align-items:center;border-bottom:3px solid #13275A;padding-bottom:3mm}
.top img{height:16mm} .top p{margin:0;font-size:9pt;color:#555;text-align:right}
.lede{font-size:11.5pt;color:#14213F}
.box{border:1.5px solid #13275A;border-radius:3mm;padding:3mm 4mm;margin:3mm 0}
.gold{border-left:4px solid #D49A3A;background:#FBF8F2;padding:2.5mm 4mm;margin:3mm 0}
.src{font-size:8.6pt;color:#444} .src li{margin-bottom:.8mm;word-break:break-all}
.pb{page-break-before:always}
.foot{position:fixed;bottom:-10mm;left:0;right:0;font-size:8pt;color:#666;border-top:1px solid #ccc;padding-top:1.5mm}
a{color:#13275A}`;
const page = (title, lede, body, sources) => `<!doctype html><html lang="en-GB"><head><meta charset="utf-8"><title>${title}</title><style>${css}</style></head><body>
<div class="top"><img src="${logo}" alt="AFV Property Services"><p>AFV Property Services<br>Better homes, better value.<br>${DATE}</p></div>
<h1>${title}</h1><p class="lede">${lede}</p>
${body}
<h2>Sources</h2><ul class="src">${sources.map((s) => `<li>${s}</li>`).join('')}</ul>
<div class="foot">General information only, not legal, financial, mortgage or debt advice. Check the official sources for current rules. AFV Property Services is the trading name of [Registered company name, number and office].</div>
</body></html>`;

const guides = {
  'first-time-buyer-checklist': page('First-time buyer checklist', 'The steps to buying your first home in England, in order, with the official places to check the current rules.', `
<h2>1. Before you start looking</h2><ul>
<li>Work out your full budget: deposit, legal fees, surveys, moving costs and any Stamp Duty.</li>
<li>Check your credit report with the main credit reference agencies and fix any mistakes.</li>
<li>Look at schemes for first-time buyers, such as a Lifetime ISA, and check the current rules on GOV.UK.</li>
<li>Check Stamp Duty: first-time buyers may pay less. Use the current rates on GOV.UK.</li>
<li>Speak to a mortgage adviser or lender to get an agreement in principle.</li></ul>
<h2>2. When you find a home</h2><ul>
<li>Read the material information: price, tenure, council tax band and, for leaseholds, lease length, service charge and ground rent.</li>
<li>Check the energy rating on the official energy certificate register.</li>
<li>Check the long-term flood risk for the address on GOV.UK.</li>
<li>Visit at different times of day; look at transport, schools and shops.</li></ul>
<div class="gold">Ask the seller or agent: why is the home being sold, how long has it been on the market, and what is included in the price?</div>
<h2 class="pb">3. Making an offer and buying</h2><ul>
<li>Instruct a solicitor or licensed conveyancer, through the Law Society or the Council for Licensed Conveyancers.</li>
<li>Book a survey. The lender's valuation is not a survey of the home's condition.</li>
<li>Your conveyancer checks the title with HM Land Registry and runs local searches.</li>
<li>Read every document before you sign, and ask about anything you do not understand.</li>
<li>Arrange buildings insurance from exchange of contracts.</li></ul>
<h2>4. Free, independent guidance</h2><ul>
<li>MoneyHelper: free, government-backed guides and calculators on buying a home.</li>
<li>GOV.UK: "How to buy a home", a step-by-step guide.</li></ul>
<div class="box">AFV Property Services helps people find homes in East Suffolk, west London, the West Midlands and west Cumbria. We do not give mortgage or financial advice.</div>`,
  ['GOV.UK, How to buy a home: https://www.gov.uk/government/publications/how-to-buy-a-home', 'GOV.UK, Stamp Duty Land Tax rates: https://www.gov.uk/stamp-duty-land-tax/residential-property-rates', 'GOV.UK, Lifetime ISA: https://www.gov.uk/lifetime-isa', 'GOV.UK, Find an energy certificate: https://www.gov.uk/find-energy-certificate', 'GOV.UK, Check long-term flood risk: https://www.gov.uk/check-long-term-flood-risk', 'GOV.UK, HM Land Registry property information: https://www.gov.uk/search-property-information-land-registry', 'MoneyHelper: https://www.moneyhelper.org.uk/', 'Law Society, Find a Solicitor: https://solicitors.lawsociety.org.uk/', 'Council for Licensed Conveyancers: https://www.clc-uk.org/']),

  'selling-your-home-guide': page('Selling your home: questions to ask', 'If you are thinking about selling to a property company or quick-sale buyer, these questions help you compare offers fairly. They apply to every buyer, including us.', `
<div class="gold">A direct sale to a property company is usually below open-market value. We recommend you take independent advice and compare any offer with an estate agent's valuation.</div>
<h2>About the buyer</h2><ul>
<li>Are you buying the property yourselves, or passing it to another buyer?</li>
<li>Can you show proof that the funds are available?</li>
<li>Are you a member of a property redress scheme, and what is your membership number?</li>
<li>Are you registered with HMRC for anti-money laundering supervision, if your business needs to be?</li></ul>
<h2>About the offer</h2><ul>
<li>What exactly is the offer, and what could change it after a survey or valuation?</li>
<li>What fees are there, who pays them, and can I have them in writing?</li>
<li>How does the offer compare with at least one independent estate agent valuation?</li>
<li>Is there a deadline, and why? Be wary of pressure to decide on the spot.</li></ul>
<h2 class="pb">About the legal side</h2><ul>
<li>Can I use my own solicitor or conveyancer? You should always be able to.</li>
<li>What happens if the sale falls through? Would I owe anything?</li>
<li>When would the money reach me, and what has to happen first?</li></ul>
<h2>Your options, in plain terms</h2><ul>
<li><b>Estate agent:</b> marketing to the open market, usually the highest price but slower and less certain.</li>
<li><b>Auction:</b> a fixed timescale, with fees and a reserve price to agree.</li>
<li><b>Direct sale to a company:</b> often quicker and simpler, usually at a lower price.</li></ul>
<div class="box">AFV's role: AFV may buy your home directly or introduce you to a buyer [role to be confirmed]. We will tell you which, in writing, before you agree to anything. Fees: [to be confirmed], shown up front.</div>`,
  ['GOV.UK, How to sell a home: https://www.gov.uk/government/publications/how-to-sell-a-home', 'Competition and Markets Authority, quick house sales sector: https://www.gov.uk/cma-cases/providers-in-the-quick-house-sales-sector-investigation', 'GOV.UK, Redress schemes for property agents: https://www.gov.uk/redress-scheme-estate-agencies', 'The Property Ombudsman: https://www.tpos.co.uk/', 'Property Redress Scheme: https://www.theprs.co.uk/', 'Law Society, Find a Solicitor: https://solicitors.lawsociety.org.uk/']),

  'repossession-free-help-guide': page('Facing repossession: where to get free help', 'If you are behind on mortgage payments or have received court papers, free, independent help is available. The earlier you use it, the more options you are likely to have.', `
<div class="box"><b>AFV is not a debt adviser, a mortgage adviser or a legal adviser.</b> Please speak to one of the free services below first. Never pay for debt advice: it is free.</div>
<h2>First steps</h2><ul>
<li>Do not ignore letters from your lender or the court. Note any dates, especially a hearing date.</li>
<li>Talk to your lender as early as you can. Lenders are expected to work with borrowers in difficulty before going to court.</li>
<li>Get free advice: an adviser can look at your income, your other debts and what your lender has offered.</li></ul>
<h2>Free, independent help</h2><ul>
<li><b>MoneyHelper</b>: free, government-backed money guidance, and a tool to find free debt advice.</li>
<li><b>Shelter</b>: housing advice on repossession in England (Shelter Cymru in Wales).</li>
<li><b>Citizens Advice</b>: help with mortgage debts online, by phone or in person.</li>
<li><b>StepChange Debt Charity</b>: free debt advice, including on repossession.</li>
<li><b>National Debtline</b>: free, independent debt advice.</li></ul>
<h2 class="pb">If you have a court hearing</h2><ul>
<li>You may be able to get free legal advice on the day of your hearing, whatever your income, through the Housing Loss Prevention Advice Service.</li>
<li>You may be able to get temporary protection from creditors through the Breathing Space scheme, applied for by a debt adviser.</li></ul>
<h2>If you are thinking about selling</h2>
<p>Some people decide, after advice, that selling is right for them. A quick sale to a company is usually below open-market value, so compare any offer with an estate agent's valuation, take your time, and never sign anything before you have taken independent advice.</p>
<div class="gold">AFV does not offer sale-and-rent-back. Be cautious of anyone who offers to buy your home and rent it back to you: this is a regulated activity, and the firm must be authorised by the Financial Conduct Authority.</div>`,
  ['GOV.UK, Repossession, get advice: https://www.gov.uk/repossession/get-advice', 'GOV.UK, Legal aid for possession proceedings (HLPAS): https://www.gov.uk/guidance/legal-aid-for-possession-proceedings', 'GOV.UK, Breathing Space guidance: https://www.gov.uk/government/publications/debt-respite-scheme-breathing-space-guidance', 'MoneyHelper: https://www.moneyhelper.org.uk/', 'Shelter: https://england.shelter.org.uk/housing_advice/repossession', 'Citizens Advice: https://www.citizensadvice.org.uk/debt-and-money/mortgage-problems/how-to-deal-with-mortgage-debts/', 'StepChange: https://www.stepchange.org/debt-info/debt-collection/house-repossession.aspx', 'National Debtline: https://nationaldebtline.org/', 'FCA Handbook, regulated sale and rent back (PERG 14.4A): https://www.handbook.fca.org.uk/handbook/PERG/14/4A.html']),

  'property-wholesaling-guide': page('Property wholesaling: a plain guide', 'What property wholesaling (often called deal sourcing) is, how it usually works, and the checks to make on any sourcer, including us.', `
<h2>What it is</h2>
<p>A property sourcer finds a property, agrees terms with the owner, and introduces the opportunity to an investor, who buys directly from the owner. The sourcer is usually paid a fee by the investor.</p>
<h2>How it usually works</h2><ul>
<li>The sourcer finds an owner who wants a straightforward sale, often of a property that needs work.</li>
<li>The owner and sourcer agree a price and terms in principle.</li>
<li>The sourcer shares the details with investors, with the owner's agreement.</li>
<li>An investor agrees to buy; both sides use their own solicitors; the investor pays the sourcing fee as agreed in writing.</li></ul>
<h2>Checks to make on any sourcer</h2><ul>
<li>Membership of a government-approved property redress scheme, with the membership number.</li>
<li>Registration with HMRC for anti-money laundering supervision, where required.</li>
<li>Registration with the Information Commissioner's Office for handling personal data.</li>
<li>Written terms that state the fee, when it is paid and whether any part is refundable.</li></ul>
<h2 class="pb">For owners</h2><ul>
<li>A sale through a sourcer is usually below open-market value. Get an independent estate agent valuation.</li>
<li>Ask who the eventual buyer will be and whether you pay any fee.</li>
<li>Use your own solicitor, and do not feel pressured to decide quickly.</li></ul>
<h2>For investors</h2><ul>
<li>Check the figures yourself: price, refurbishment costs, rent or resale value, and fees.</li>
<li>Ask for evidence behind every figure, such as comparable sales and lettings.</li>
<li>Take independent legal and tax advice before you commit.</li></ul>
<div class="box">AFV's role: [to be confirmed, with redress scheme and HMRC anti-money laundering registration]. Fees: [sourcing fee to be confirmed], shown up front.</div>`,
  ['GOV.UK, Redress schemes for property agents: https://www.gov.uk/redress-scheme-estate-agencies', 'GOV.UK, Money laundering supervision for estate agency businesses: https://www.gov.uk/guidance/registration-guide-for-estate-agency-businesses', 'The Property Ombudsman: https://www.tpos.co.uk/', 'Property Redress Scheme: https://www.theprs.co.uk/', 'ICO, data protection fee: https://ico.org.uk/for-organisations/data-protection-fee/'])
};

const b = await chromium.launch();
const p = await b.newPage();
for (const [name, html] of Object.entries(guides)) {
  await p.setContent(html, { waitUntil: 'load' });
  await p.pdf({ path: join(OUT, `${name}.pdf`), format: 'A4', printBackground: true });
  const pages = (readFileSync(join(OUT, `${name}.pdf`), 'latin1').match(/\/Type\s*\/Page[^s]/g) || []).length;
  console.log(name, 'pages', pages);
}
await b.close();
