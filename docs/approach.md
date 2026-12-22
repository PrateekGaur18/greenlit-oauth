# Approach

## The problem

A developer building an agent wants users to connect their Gmail or Slack. Someone has to register an OAuth app with that provider. The app is what the user sees on the "Allow access?" screen, and the provider can limit it, review it or refuse it.

With Composio the pieces fit like this: the provider's OAuth app gives a client ID and a client secret, those go into a Composio auth config, and each user who connects through it becomes one connected account. The OAuth app is either Composio's (managed auth) or the developer's own (a custom auth config).

So the first question isn't "how do I register an app?" but "do I need my own?" If so, the next surprise is that **working in a test and being allowed to launch are different things**, often weeks apart.

## What I found

- **Most OAuth toolkits need your own app.** On 22 December 2026, Composio's directory of toolkits that support OAuth listed 1,089, and 159 had a managed app. For the other 930, you register one yourself.
- **When a managed app exists, it is often enough.** Composio says managed apps work in production, so every guide shows that route first and says when your own app is worth it.
- **None of the four Composio guides I read gives a setup time or a review wait.** They were GitHub, Gmail, LinkedIn and Slack. They explain the setup, and Gmail's also covers verification, but a developer still can't tell a product manager when they will launch.
- **Each provider's hard part is different:**

| App | What decides your launch date |
|---|---|
| GitHub | Each customer's organisation owner, not GitHub |
| Slack | Marketplace review, and a reading limit you can't see in your own workspace |
| Gmail | Whether your agent reads mail or only sends it |
| LinkedIn | Which product you need, and a ban on automated posting |
| QuickBooks | An assessment for every app that touches a real company, even a private one |

## What two real setups taught me

An AI agent followed the GitHub and Gmail guides in real accounts of mine, as far as the sign-in screen. I signed in and accepted the terms.

- **Docs research missed things that a real form shows.** Google's client form has a box for AI agents. Its Workspace MCP servers reject clients without it, and the guide hadn't mentioned it.
- **An agent can do more than the guides first said.** It filled in both providers' forms in a signed-in browser. People still had to sign in, accept terms and decide to go ahead.
- **Exact error messages are worth collecting.** Both attempts ended with one, and both guides now quote it with the fix.

So a guide should not count as finished until someone has tried it.

## Decisions

**Five guides, chosen for different obstacles.** Five similar apps would only prove the template can be filled in. These five test whether one format can handle owner approval, marketplace review, a security assessment, a terms conflict and a production gate.

**The managed-app question comes first.** Every guide opens with "Do you need your own app?", because for 159 toolkits the honest answer is "maybe not yet".

**Two stages on every guide.** "Try it yourself" and "Let your users connect" each get their own steps, your time, the wait for approval and a difficulty. One combined number would hide the thing that delays launches.

**"Provider doesn't say" is an answer.** When there is no published wait, the guide says so. An estimate is always labelled as an estimate.

**Every step says who does it.** The agent can do it, the agent prepares it and you submit, or only you can do it. People keep sign-ins, legal terms and submissions.

**Three small jobs, not one big agent.** A light model finds the pages. A stronger one reads them all at once and pulls out facts with quotes. Then it writes the guide from those facts only, with no web access. When the strong free models are busy or used up, the light model does all three jobs, and the guide says so at the top. That happens often: it wrote every guide in my last round of tests. My first version was one agent doing everything, and it stopped after one page and five facts.

**Code checks the evidence, not the model.** Real runs showed what a model gets wrong, so code now enforces it. The main rule: when the agent is not sure, the guide says "we could not establish this", and never shows a confident wrong answer. The full list of rules is at the end of this page.

**I audited the live agent and it failed.** On 22 December 2026 the agent wrote guides for seven app names, and an independent AI checker compared each one with the provider's own docs. Most facts were real, and the own-app part of all seven guides was still unsafe to follow. The commonest fault: a review for a marketplace listing shown as the review before users can connect. A found quote proves the words exist. It does not prove the guide answers the right question. I moved those decisions from the prompt into code and reran six apps. Independent checkers then passed four of the six. The checks page has the detail.

**Free services.** The live agent uses Google Gemini's free tier and Tavily's free search, so anyone can run this repo at no cost. The price is daily limits: the strong models allow 20 requests a day each, and the light ones 500. That is why finding pages goes to the light models. On Gemini's free tier Google may use what is sent, so the form asks for an app name only.

**The library was written differently from live guides.** Claude Opus 5.6 researched and wrote the five library guides in Claude Code, with more time per app. Live guides use the same format, prompts and quote check, but a faster model and a few minutes. They are labelled "agent-generated, not reviewed by a person". Expect them to be thinner.

**What I cut to keep it focused:** more than five library guides, accounts, an admin panel, creating apps on the developer's behalf, and a full connection through Composio. The two real setups stop at the provider's sign-in screen.

## Getting to 100 guides

1. **Order.** Start with the managed directory, sorted by how often developers bring their own app or fail to connect. Composio has that data and I don't. Within that, do apps with a review first, since a missing guide costs weeks there and minutes elsewhere.
2. **Draft.** The agent writes the draft. The code checks every quote.
3. **Review.** A separate reviewer checks at least three key claims per guide, always including every wait time, seeing only the claim and link. In my sample, 9 of 35 claims needed rewording, so this step can't be skipped. A guide joins the library when nothing is left wrong. For the most-used apps, also do one real setup as far as the sign-in screen.
4. **Refresh.** Recheck quotes weekly, which needs no model. If a quote disappears, mark that claim out of date and rerun the research. Recheck every wait time monthly.
5. **Learn.** Ask developers how long approval really took. Real waits from users would be better than any provider estimate, and nobody publishes them.

**What to measure:** how many developers who open a guide get a working connection, and the days from first visit to approval.

**Cost per guide.** Free-tier runs cost nothing in fees. The real cost is review time, which I have not measured.

## The rules code enforces

Each one came from a real run that went wrong. The library guides are held to the same questions by hand, not by these rules.

- A quote that isn't on its page is refused.
- "Official source" is decided by the page's address. The model had given that label to a blog.
- An email address must appear on the page. The model once invented one for Pipedrive, where the page hides the real address.
- A live guide links only to the provider's own pages that the agent read, and to Composio. Otherwise a web page could plant a link in it.
- "This app has no OAuth" is not accepted until the agent has opened the provider's own docs.
- A review counts as the gate for users only if a quoted fact says so. A review for a marketplace or store listing goes on its own line, marked optional. With no proof either way, the guide says "We could not establish what you must pass before your users can connect".
- A wait is shown only when a quoted fact about review time states that same number. The model once added two figures together and called the sum official.
- Facts about the provider's other products are left out and do not count towards the minimum. If no fact mentions registering an app, no OAuth guide is written.
- Steps for work Composio does (exchanging the code, refreshing tokens) are removed, and "copy the redirect URL" is moved ahead of "create the app".
- A name is matched to Composio's list by name, slug and other known names. A loose match is marked as one. No match reads "we could not match this name", never "Composio has no app for it".
- A library app typed under another name ("Intuit QuickBooks") opens the library guide. No second guide is written.
