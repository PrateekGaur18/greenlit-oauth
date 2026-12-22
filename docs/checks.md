# What we checked

Guides like these go wrong quietly, so we checked them in three ways. This page shows what held up, what we had to fix and what we still don't know.

| Check | How | Result |
|---|---|---|
| Every quote | Our code reopened each cited page and searched for the exact words | 145 of 145 quotes found, 24 of them only after opening the page in a real browser |
| 35 key claims | A separate AI reviewer saw only the claim and its link, not our guide | 26 confirmed, 9 corrected, 0 wrong |
| Real setup attempts | We follow the guide ourselves | GitHub and Gmail: we created a real OAuth app for each and went as far as the sign-in screen. Most of what we checked held. We corrected several steps and found a Google setting for AI agents that we had missed |

**The main lesson: a matching quote is not enough.** All 35 reviewed claims have a quote that is on the cited page. The reviewer still found 9 that said too much, usually because we had dropped an exception. So a found quote shows where a claim came from, and it takes a second reader to show that the claim is right.

## Our real setup attempt: GitHub

On 22 December 2026 an AI agent followed our GitHub guide in a real, personal account, with the owner's permission.

| What the guide said | What happened | Result | What changed |
|---|---|---|---|
| You can register an app yourself, and we found no review | The app existed as soon as the form was submitted | **Confirmed** | Now marked Tested |
| For local testing, the port can differ from the registered one | Registered without a port, then asked for port 8799. The sign-in screen opened | **Confirmed** | Now marked Tested |
| Only a person can register the app | An agent filled in the form in a signed-in browser | **Corrected** | The step now says an agent can prepare it and you check it |
| Paste the address as the "callback URL" | The form calls it "Redirect URI", and also offers wildcard matching | **Corrected** | The step uses the words on the form |
| "Get a client secret" | A new app has none until you click "Generate a new client secret" | **Corrected** | The step names the button |
| A wrong address shows "a redirect or callback URL error" | We caused it on purpose and read the exact message | **Improved** | The guide quotes the message, so you can search for it |

**Where the agent stopped:** at the sign-in screen. The account owner has to approve the connection and create the secret. We have not tested the token exchange, the Composio connection or an organisation's approval.

## Our real setup attempt: Gmail

The same day, an agent followed our Gmail guide in a real, personal Google account. The owner agreed to Google's terms.

| What the guide said | What happened | Result | What changed |
|---|---|---|---|
| Nothing about a setting for AI agents | Google's form has a box, "Use this client for an AI-powered agent". Its docs say agents need their own client, and its Workspace MCP servers reject clients without the setting | **We had missed this** | Now part of the client step, with a matching fix under "If you get stuck". Whether a ticked client works with Composio is still untested |
| Sending mail is sensitive. Reading mail, even only headers, is restricted | Google's console sorted all four permissions we tried the same way | **Confirmed** | Now marked Tested |
| Google checks the domains in your redirect addresses | A Composio address put composio.dev on our app's own domain list | **Confirmed** | The step says so. Whether Google accepts it in review is still unknown |
| Add yourself as a test user | Without that, even the app's creator is blocked | **Improved** | The guide says why, and quotes the exact error |
| Don't choose "Personal" as the audience | The form offers only Internal and External. Personal mode is a separate setup | **Corrected** | The step explains the difference |
| Only a person can do the console steps | An agent filled in the forms in a signed-in browser | **Corrected** | Two steps now say an agent can prepare them |

**Where the agent stopped:** at Google's "Access blocked" screen. Agreeing to Google's terms was the owner's decision. We submitted nothing for review, and we have not tested a mailbox connection or Composio.

## Things we learned that changed the guides

- **Slack's biggest limit doesn't show up in your own test.** Your own workspace reads messages at normal speed. Other workspaces get 1 request a minute until the app is Marketplace-approved. The guide names it as the biggest blocker.
- **Composio has two managed Slack apps.** Its docs say Slack approved the Standard one, but that one doesn't receive new-message triggers. Our first draft missed this; the guide now makes it the first decision.
- **LinkedIn's posting permission is self-serve, but its API terms forbid automating posts.** We could not settle where an agent stands, so the guide says to ask LinkedIn first and includes the message.
- **A fresh reader found gaps that we had missed.** Two AI readers got one guide each and nothing else. Both could say where to start, the times, the blocker and the next action. They also showed us that the guides never said the times were only for your own app, and gave no steps for the managed one. Fixing that led us to a step we had missed: your own app is ignored until your code passes its auth config ID.
- **Two Composio pages show different callback URLs.** Every guide says to copy the one in your dashboard instead of printing one.
- **Google says external AI agents must use its MCP servers or gwscli from 1 February 2027.** We could not establish how this applies to calls made through Composio.

## Claim by claim


### GitHub

| Claim we first wrote | Source | Result | What the reviewer saw | What changed |
|---|---|---|---|---|
| GitHub says GitHub Apps are generally preferred over OAuth apps. | [docs.github.com](https://docs.github.com/en/apps/creating-github-apps/about-creating-github-apps/deciding-when-to-build-a-github-app) | **Confirmed** | The page says this, qualified with 'In general'. | Nothing |
| New organizations have OAuth app access restrictions enabled by default. | [docs.github.com](https://docs.github.com/en/organizations/managing-oauth-access-to-your-organizations-data/about-oauth-app-access-restrictions) | **Confirmed** | The page states this for newly created organizations and adds that owners can disable the restrictions. | Nothing |
| When an organization has not approved the app, the app can only reach that organization's public resources. | [docs.github.com](https://docs.github.com/en/apps/oauth-apps/using-oauth-apps/authorizing-oauth-apps) | **Corrected** | The public-only limit is stated for organizations with OAuth app access restrictions; without them the app is automatically authorized for the organization's resources. | When an organization with OAuth app access restrictions enabled has not approved the app, the app can only access that organization's public resources. |
| From 5 January 2027, newly registered OAuth apps only support expiring user access tokens. | [docs.github.com](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps) | **Corrected** | The page limits the change to GitHub.com and says GitHub Enterprise Server instances may not yet support expiring tokens. | From 5 January 2027, newly registered OAuth apps on GitHub.com will only support expiring user access tokens. |
| Expiring access tokens last eight hours and refresh tokens lapse after six months without use. | [docs.github.com](https://docs.github.com/en/apps/oauth-apps/building-oauth-apps/authorizing-oauth-apps) | **Confirmed** | The page gives exactly these two lifetimes for expiring tokens. | Nothing |

### Gmail

| Claim we first wrote | Source | Result | What the reviewer saw | What changed |
|---|---|---|---|---|
| In Testing, a test user's authorization, including any refresh token, expires seven days after consent. | [support.google.com](https://support.google.com/cloud/answer/15549945) | **Corrected** | Apps requesting only name, email address and profile scopes (including Sign in with Google) are exempt from the seven-day expiry. | In Testing, a test user's authorization, including any refresh token, expires seven days after consent, unless the app requests only name, email address and profile scopes. |
| The unverified-app user cap (100 new users) applies for the project's lifetime and cannot be reset. | [support.google.com](https://support.google.com/cloud/answer/15549945) | **Confirmed** | The page says the cap lasts the project's lifetime and cannot be reset, though quotas might be adjusted for specific apps and the cap does not apply when only approved scopes are requested. | Nothing |
| Brand verification usually takes minutes when automated, or 2-3 business days if it needs manual review. | [developers.google.com](https://developers.google.com/identity/protocols/oauth2/production-readiness/brand-verification) | **Confirmed** | The body text matches, although the summary box on the same page says brand verification typically takes 2-3 business days. | Nothing |
| Google estimates 10 business days for sensitive-scope verification, not guaranteed. | [support.google.com](https://support.google.com/cloud/answer/13463817) | **Confirmed** | The table gives 10 business days and says estimates are not guaranteed and vary with developer responsiveness. | Nothing |
| Google estimates 6 weeks for restricted-scope verification, not guaranteed and dependent on developer responsiveness. | [support.google.com](https://support.google.com/cloud/answer/13463817) | **Confirmed** | The table gives 6 weeks with the same not-guaranteed footnote. | Nothing |
| A restricted-scope app that can access the data from or through a server must pass a security assessment. | [developers.google.com](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification) | **Corrected** | The claim drops the page's exceptions (such as personal use, testing and internal use), and the page mostly specifies a third-party server. | A restricted-scope app that can access the data from or through a third-party server must pass a security assessment, unless it qualifies for an exception such as personal, testing or internal use. |
| Restricted-scope apps must be reverified and reassessed at least every 12 months after the assessor's approval letter. | [developers.google.com](https://developers.google.com/identity/protocols/oauth2/production-readiness/restricted-scope-verification) | **Confirmed** | The page says this for keeping access to verified restricted scopes, within its section on apps that need a security assessment. | Nothing |
| From 1 February 2027, external AI agents accessing Workspace data must use Google Workspace MCP servers or gwscli. | [developers.google.com](https://developers.google.com/workspace/guides/quota-usage-tiers) | **Confirmed** | The page states the requirement for external AI agents or similar tools, and also says direct REST callers are limited to Standard Tier quotas. | Nothing |

### LinkedIn

| Claim we first wrote | Source | Result | What the reviewer saw | What changed |
|---|---|---|---|---|
| A Page super admin must approve the app's verification link within 30 days. | [linkedin.com](https://www.linkedin.com/help/linkedin/answer/a1665329) | **Confirmed** | The page says the super admin has 30 days to verify the app with the unique URL. | Nothing |
| Community Management APIs are only for registered legal organisations with commercial use cases. | [learn.microsoft.com](https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review) | **Confirmed** | The page says this, prefaced by 'At this time'. | Nothing |
| Advertising API Standard tier upgrade review can take up to 30 business days. | [learn.microsoft.com](https://learn.microsoft.com/en-us/linkedin/shared/linkedin-api-partner-support-guide) | **Confirmed** | The page gives up to 30 business days for the Advertising API Standard tier request. | Nothing |
| A vendor selling approval help says Community Management review commonly takes one to four weeks. | [singhamandeep.com](https://singhamandeep.com/linkedin-community-management-api-access/) | **Confirmed** | The vendor page says this, although its own FAQ also gives 10-20 days. | Nothing |
| One developer reports waiting two weeks before being rejected for identity vetting. | [richardfu.net](https://www.richardfu.net/linkedin-api-approval-rejected-organizational-website/) | **Confirmed** | The developer reports this, but describes the product under review as 'Share on LinkedIn', not Community Management. | Nothing |
| A rejected Community Management request cannot be retried on the same app; create a new one. | [learn.microsoft.com](https://learn.microsoft.com/en-us/linkedin/marketing/community-management-app-review) | **Confirmed** | The page says a rejected applicant must create a new app and cannot re-apply with the existing one. | Nothing |
| The API Terms forbid using the content or APIs to automate posting on LinkedIn. | [linkedin.com](https://www.linkedin.com/legal/l/api-terms-of-use) | **Confirmed** | The clause is there, subject to 'except as expressly set forth herein' and to vetted-program Additional Terms controlling on conflict; the terms were last revised in December 2022. | Nothing |

### Slack

| Claim we first wrote | Source | Result | What the reviewer saw | What changed |
|---|---|---|---|---|
| The Slack API Terms bar commercially distributing an app without a separate agreement, usually Marketplace submission plus agreement. | [slack.com](https://slack.com/terms-of-service/api) | **Confirmed** | The terms forbid commercial distribution (anything users could pay for, including freemium or a free app tied to a paid product) without a separate agreement, which for most apps means Marketplace submission and agreement. | Nothing |
| Unlisted apps get 1 request per minute on conversations.history. | [docs.slack.dev](https://docs.slack.dev/reference/methods/conversations.history#non-marketplace-rate-limits) | **Corrected** | The limit applies only to non-Marketplace apps distributed outside their own org that were created, or newly installed, after 29 May 2025; internal apps and earlier installs keep Tier 3. | Non-Marketplace apps distributed outside their own org get 1 request per minute (max 15 messages) on conversations.history if created after 29 May 2025, or for new installs of older apps after that date; internal apps and earlier installs are not affected. |
| Marketplace submission is blocked unless the app is installed on 10 or more workspaces active in the past 28 days. | [docs.slack.dev](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide#prerequisites) | **Corrected** | The page exempts security and compliance partners working with the Discovery API. | Marketplace submission is blocked unless the app is installed on 10 or more workspaces active in the past 28 days (security and compliance partners using the Discovery API are exempt). |
| Preliminary review feedback takes up to 10 business days. | [docs.slack.dev](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide#when-to-submit) | **Confirmed** | The page says preliminary feedback generally takes up to 10 business days, and resubmitting resets the queue position for the next stage. | Nothing |
| Functional review feedback takes up to 10 weeks for new submissions. | [docs.slack.dev](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide#functional) | **Confirmed** | The page gives up to 10 weeks for functional review feedback on new submissions, and says times vary with volume. | Nothing |
| One team reports four rejection rounds over four months before Marketplace listing. | [getqevo.com](https://www.getqevo.com/blog/slack-app-review) | **Confirmed** | Qevo's own blog, dated 2026-08-19, reports four rounds of rejections over four months and says the app is now live on the Marketplace. | Nothing |
| Updates to already published apps take up to 6 weeks in functional review. | [docs.slack.dev](https://docs.slack.dev/slack-marketplace/slack-marketplace-review-guide#functional) | **Confirmed** | The page gives up to 6 weeks for published apps resubmitting changes, noting that small copy or URL edits are usually handled much faster. | Nothing |

### QuickBooks

| Claim we first wrote | Source | Result | What the reviewer saw | What changed |
|---|---|---|---|---|
| Every app that connects to production QuickBooks Online companies, including private unlisted ones, must submit the app assessment questionnaire. | [help.developer.intuit.com](https://help.developer.intuit.com/s/article/New-app-assessment-process-FAQ) | **Confirmed** | The FAQ says any app with connections to production companies must submit the questionnaire, including private unlisted apps. | Nothing |
| Intuit says the assessment result status typically appears on the app dashboard within five minutes of submitting the questionnaire. | [help.developer.intuit.com](https://help.developer.intuit.com/s/article/New-app-assessment-process-FAQ) | **Confirmed** | The FAQ says the assessment status typically appears on the app dashboard within five minutes of submission. | Nothing |
| A third-party integration vendor advises budgeting 1 to 3 weeks for Intuit's app assessment. | [apideck.com](https://www.apideck.com/blog/how-to-integrate-your-app-with-quickbooks-online) | **Confirmed** | Apideck, which sells a unified accounting API, says to budget 1-3 weeks under its app assessment section. | Nothing |
| After submitting for listing, Intuit emails to set up a call within two business days, and technical review responds in 10 business days once you confirm readiness. | [developer.intuit.com](https://developer.intuit.com/app/developer/qbo/docs/go-live/list-on-the-app-store/what-to-expect-during-the-review) | **Corrected** | The durations match, but the page says these response times are estimates and not a guarantee, which the claim omits. | After you submit for listing, Intuit says it will email within two business days to set up a call, and estimates a technical review response 10 business days after you confirm readiness (not guaranteed). |
| The listing security review, run by a third party, takes up to 30 business days from the start of the scan, and marketing review 5 business days after security approval. | [developer.intuit.com](https://developer.intuit.com/app/developer/qbo/docs/go-live/list-on-the-app-store/what-to-expect-during-the-review) | **Corrected** | The page adds that the 30 days follow completion of setup, may vary with vendor availability and, like all its timelines, are estimates and not guaranteed. | Intuit estimates the third-party security review at up to 30 business days from the start of the scan (after setup, subject to vendor availability) and marketing review at 5 business days after security approval; neither is guaranteed. |
| A developer quoted from Intuit's community forum reported still being in technical review about one month and 10 days after submitting. | [satvasolutions.com](https://satvasolutions.com/blog/intuit-app-store-approval-timeline-developer-guide) | **Confirmed** | The article (published January 2026) quotes a forum developer saying the app was still in technical review about 1 month and 10 days after submission; the post's own date was not seen. | Nothing |
| Listing needs a paid partner tier: a listed Builder (free) app is subject to removal unless the developer subscribes to Silver. | [developer.intuit.com](https://developer.intuit.com/app/developer/qbo/docs/get-started/partner-faq) | **Corrected** | The removal warning is for apps already listed at Builder tier, and the same page says listing is available to Gold and Platinum partners, so it does not show that Silver is enough for a new listing. | An app already listed while on the free Builder tier stays temporarily but is subject to removal unless the developer subscribes to Silver; the same FAQ also says listing is available to Gold and Platinum partners. |
| Intuit's terms forbid using, or letting third parties use, Intuit content or user data to train or fine-tune AI models. | [developer.intuit.com](https://developer.intuit.com/app/developer/qbo/docs/legal-agreements/intuit-terms-of-service-for-intuit-developer-services) | **Confirmed** | The developer terms (updated 12 November 2026, enforceable for existing developers from 12 December 2026) forbid this, including derived or aggregated data. | Nothing |

## Live agent runs

Real runs on apps outside the library, on free services. First progress showed in under a second each time.

| App typed | Why we chose it | What happened | Time | Model calls |
|---|---|---|---|---|
| Front | No page on composio.dev/auth | Full guide. Found that Front has paused app reviews until 5 January 2027 | 35 s | 9 |
| Mercury | No page on composio.dev/auth, and an ambiguous name | Took it to be the bank and wrote a full guide. Approval comes before any credentials | 55 s | 9 |
| Xero | Bring-your-own app with a cap on uncertified apps | Full guide, but thinner: no registration steps found | 91 s | 8 |
| OpenWeather | No OAuth | Said so, and linked its FAQ | 11 s | 3 |
| Zorblaxify | Made-up name | Said it could not find the app | 3 s | 1 |
| Help Scout | On the public site while Google's stronger free models were overloaded | Guide written by a lighter model, and labelled so. It says it could not find whether a review applies | 107 s | 9 |

The separate reviewer then checked 35 claims from the Front and Mercury guides: 32 confirmed, 3 said slightly too much, 0 wrong. It also found a rule that the Front guide had missed, on how AI agents may connect. The agent now looks for such rules on every app.

**What early runs got wrong, and what we changed**

- The first version read one page and stopped at five facts. We split the work into three steps.
- It named a contact address that Pipedrive's page doesn't show. The page hides the real one, and the model had filled the gap. Code now restores hidden addresses and refuses any address that isn't on the page.
- It labelled a blog as an official source. Code now decides that from the page's address.
- It said OpenWeather has no OAuth on the strength of another company's blog. It must now open the provider's own pages first.
- On the public site, Google's stronger free models were overloaded. One run failed and the next took 220 seconds. The agent now tries other models, stops waiting for slow ones, and labels a guide written by a lighter model.
- That lighter model turned "we found no review rule" into "Easy, 0 minutes". Code now never rates a launch Easy unless the evidence says something about review.


## What we could not find out

Each guide lists these too. We left the gap instead of guessing.

### GitHub

- Whether GitHub ever reviews an OAuth app before other users can authorise it. We found no such requirement, and no statement that there is none.
- How long organisation owners take to approve an app. GitHub gives no figure.
- How long GitHub takes to review publisher verification or a Marketplace listing. We found no official figure and no first-hand report we could confirm.
- Whether an OAuth app can be created through an API, a manifest or URL parameters. We found this documented only for GitHub Apps.
- How GitHub creates the client secret and whether it is shown only once. We found no official page, so save it as soon as you see it.
- Exactly when a refresh token lapses. One GitHub page says after six months without use; another says after six months.
- Whether Composio accepts GitHub App credentials. We did not check this; ask Composio before you build.

### Gmail

- The managed Composio app's permissions, user limits and review status with Google. We did not check them.
- How the 1 February 2027 rule for external AI agents applies to calls made through Composio.
- Whether an OAuth client marked for AI agents works with Composio's Gmail tools. We ticked the box but did not connect a mailbox.
- Whether Google's 6-week estimate for reading mail includes the security assessment.
- What the security assessment costs or how long it takes, according to Google. Only vendor prices and community reports were found.
- How long a review really takes. Google's own pages give different figures, and one warns verification might take several months.
- A direct Google contact for a stuck review, beyond replying to the review email.
- How often Google rejects apps, and the most common reasons.
- A documented command-line or API way to set up the consent screen or create a web OAuth client.
- The names of the authorized assessors: Google's page shows them only as logos.

### LinkedIn

- Whether posts that a member approves one by one count as automated posting under LinkedIn's API terms.
- How long review takes for Community Management (Development or Standard tier) or the Advertising Development tier. LinkedIn publishes no figure.
- Whether Page super admin verification is required for the two self-serve products.
- How the separate app rule for Community Management fits with the API terms, which bar using several apps for similar purposes to get round call limits. Use the second app only for company Pages.
- Whether there is ever a delay after adding a self-serve product. LinkedIn publishes no time for it.
- What happens if you are still on the Development tier after twelve months.
- Whether LinkedIn charges any fee for API access. We found none stated.
- Whether app creation or product requests can be automated. We found no official way.

### Slack

- Total time to Marketplace approval. Slack only gives "up to" figures for each stage. One team reports 4 rejection rounds over 4 months, which is a single case.
- How long the security review takes, and whether every app gets one. One Slack page says reviews may be performed; a May 2025 changelog says one happens before publishing.
- Which usage minimum Slack applies in practice: 10 active workspaces, or the looser 10 workspaces and 20 monthly users wording.
- Whether a pilot with paying customers is allowed while the app is unlisted. The API Terms and the distribution page pull in different directions.
- How long a customer's workspace owner takes to approve an app. Each customer decides.
- How often Slack rejects Marketplace submissions.
- A direct contact for the Marketplace review team before you submit.
- Any API to turn on public distribution or submit for review. We found none, so plan to do both by hand.
- Slack's own list of the public distribution checks. Only a community source lists them.

### QuickBooks

- How long manual review takes after a rejected assessment or follow-up questions. Intuit publishes no figure.
- Common reasons for rejection. Intuit publishes requirements only.
- Which paid tier allows a store listing. Intuit's FAQ says Silver avoids a delisting, but also says listing is for Gold and Platinum partners.
- Whether unlisted production apps have a cap on connections. We found none stated. One Intuit page says apps with over 500 connections are reviewed every year; another says all apps are.
- Whether developers outside the US, UK, Australia and Canada can get production keys or a listing, and on what terms.
- Whether a platform such as Composio may hold tokens for your own app without extra approval. Intuit's terms require processor agreements and disclosure, but we found no specific approval process.
- When the first refresh tokens expire under the five-year limit. We could not open Intuit's blog post on this.
- How the setup goes in practice. We did not create an account or an app.
