# Sources and assets

The site-intelligence view uses a curated public-source register. The canonical machine-readable records, dates, scopes, observations and limitations are in [`app/data/public_context.json`](../app/data/public_context.json). This register is distinct from private invoice and workforce evidence.

The register's stated review date is **2026-12-15**. This is a dated research snapshot, not a live monitoring feed.

## Primary public sources

| ID | Source | Publisher |
| --- | --- | --- |
| P01 | [Independence \| MP Materials](https://www.mpmaterials.com/independence) | MP Materials |
| P02 | [MP Materials Corp. Form 10-Q, quarter ended September 30, 2026](https://www.sec.gov/Archives/edgar/data/1801368/000180136826000057/mp-20260930.htm) | U.S. Securities and Exchange Commission / MP Materials Corp. |
| P03 | [MP Materials Corporate Overview — Fall 2026](https://s25.q4cdn.com/570172628/files/doc_downloads/2026/11/MP-Materials-Overview-Fall-2026.pdf) | MP Materials |
| P04 | [MP Materials Selects Northlake, Texas, as the Site of “10X,” a New U.S. Rare Earth Magnet Manufacturing Campus](https://www.mpmaterials.com/news/mp-materials-selects-northlake-texas-as-the-site-of-10X-a-new-us-rare-earth-magnet-manufacturing-campus) | MP Materials |
| P05 | [Governor Abbott Announces MP Materials Rare Earth Magnet Manufacturing Expansion In Northlake](https://gov.texas.gov/news/post/governor-abbott-announces-mp-materials-rare-earth-magnet-manufacturing-expansion-in-northlake) | Office of the Texas Governor |
| P06 | [Northlake EDC/CDC Joint Meeting Slides — May 21, 2026, Current Incentive Agreements/Obligations](https://www.town.northlake.tx.us/AgendaCenter/ViewFile/Agenda/_01012026-431?packet=true) | Town of Northlake |
| P07 | [Approval of Tax Abatement Agreement Between Tarrant County and MP Magnetics LLC, City of Fort Worth — reference 139805](https://www.tarrantcountytx.gov/content/dam/main/OpenBooks/2026_transparency_stars/tax-abatement-agreements/139805_MPMagneticsAbatementAgreement_accessible.pdf) | Tarrant County |
| P08 | [City of Fort Worth Legislation Details — M&C 22-0068](https://fortworthgov.legistar.com/ViewReport.ashx?GID=696&GUID=E90BFEAF-BDD8-4E5A-B595-E17D9DF6AF45&ID=5386413&M=R&N=Master&Title=Legislation+Details) | City of Fort Worth |
| P09 | [MP Materials Announces Transformational Public-Private Partnership with the Department of Defense to Accelerate U.S. Rare Earth Magnet Independence](https://www.sec.gov/Archives/edgar/data/1801368/000119312525157310/d43796dex991.htm) | MP Materials; filed with SEC as Exhibit 99.1 |
| P10 | [IRS privacy policy](https://www.irs.gov/privacy-disclosure/irs-privacy-policy) | Internal Revenue Service |
| P11 | [Media Kit \| MP Materials](https://mpmaterials.com/media-kit/) | MP Materials |

## Interpretation rules

- Preserve the distinction between Independence in Fort Worth and the separate 10X campus in Northlake.
- Keep company-wide figures, site commitments and program terms in their stated scope. A corporate capital-expenditure figure is not automatically a site budget.
- Label capacity targets and expected milestones as plans or targets. They do not establish present production, utilization or completion.
- Treat incentive and tax-abatement agreements as conditional obligations. Their face values do not establish cash received or current compliance.
- Separate a published fact from its analytical implication. Public context does not prove an internal invoice error.
- Retain publication dates, source locators, limitations and source URLs when updating a card.

The tax and incentive view uses public filings and agreements. Corporate income-tax returns, current site tax-payment records and current incentive-compliance submissions have not been obtained for this application.

## Official visual assets

The MP Materials logo and Independence aerial photograph are supplied from the [MP Materials media kit](https://mpmaterials.com/media-kit/). The local files preserve the downloaded asset bytes. The application presents MP Materials as the photo credit.

| Local asset | Official source | Use in this app |
| --- | --- | --- |
| `app/static/assets/mp-logo.svg` | [Official logo](https://mpmaterials.com/images/mediakit/mp-logo.svg) | Branding in the navigation corner. |
| `app/static/assets/independence-site.jpg` | [Official Independence image](https://mpmaterials.com/images/mediakit/independence/Independence%203.jpg) | Executive overview and site-intelligence panels. |

The image capture date is not supplied. The aerial is an official facility photograph; it is not a live construction-progress image, a georeferenced survey or an inspected current site plan. Its inclusion does not establish the status of any work package.

The media-kit page states that its images are available for limited use with MP Materials authorization. This repository does not relicense MP Materials trademarks or media assets.

### Asset integrity

| Asset | SHA-256 |
| --- | --- |
| `mp-logo.svg` | `3841a19eccb4c8c54868f945a700d674977c2556da18eba6fdfab6537c55e9a7` |
| `independence-site.jpg` | `02111499573e84d4306234d14b490b63227a59f08ee31b269577c0e73c89e1eb` |

## Updating public context

Edit the public-context JSON using primary sources, retaining each source URL, publication date, site/entity scope and source locator. Revisit the observation and its limitation together. A newer announcement should not silently replace an earlier contractual condition or turn a planned milestone into an achieved result.

The public synthetic demo is generated independently by `scripts/build_demo.py`. It is illustrative application data and does not derive its commercial records from these public sources or a private company corpus.
