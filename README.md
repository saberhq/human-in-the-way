<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/wordmark-dark.svg"><img alt="human-in-the-way" src="docs/images/wordmark-light.svg"></picture>

**Run many AI coding sessions on one project, and stay the one who decides.**

Created by [Saber Hafezqorani](https://saberh.com)

human-in-the-way is a kit for one person who runs several Claude Code sessions on one large project of their own: a
thesis, a research paper, a codebase, a data analysis, a book. It makes each piece of work a file that a new session
can read, has each session end its work with three lines that say what it needs from you, and shows what waits for
you on one dashboard on your own machine. Your own agent sets it up, one piece at a time, and only the pieces you
accept.

## The story behind it

Several AI sessions on one project sound like a team. In practice you become their inbox: each one wants a reminder
of what it was doing, a decision or a yes, and your day goes to reading and approving. This kit is the way of working
that turned that around during a three-month [research project](https://saberh.com/sidechain/) I worked on as a
one-person team with Claude Code, so that the sessions report to you and not the other way round. The post
[Human in the way](https://saberh.com/sidechain/posts/human-in-the-way/) tells that story, and
[why it is set up this way](docs/why.md) gives the reason behind each piece.

<picture><source media="(prefers-color-scheme: dark)" srcset="docs/images/dashboard-dark.png"><img alt="The dashboard on the kit's demo project: the sessions on the left, the questions that need you on the right, and along the foot the repository, the plan's usage and the kit's version" src="docs/images/dashboard-light.png"></picture>

## Quick start

Open Claude Code in your project's folder and say:

    Read https://github.com/saberhq/human-in-the-way and set up my project with it. Ask me each choice.

That is the whole start. Your agent then:

1. tells you what it found in your folder;
2. asks one question at a time, each with a default you take by saying "yes";
3. shows you every file before it writes it;
4. tells you what to type when a step is yours: two commands that install the plugin, and one line that turns it on.

To look at a demo first, or to install the plugin yourself, see [installing by hand](docs/install.md).

## What you get

Seven pieces. Take all of them, or only the first.

| | piece | what it gives you |
|---|---|---|
| 1 | [The rules file](docs/rules.md) | one block of rules that every session reads at its start: who it writes for, what needs your go, the shape of a reply |
| 2 | [Tasks and hand-offs](docs/tasks-and-handoffs.md) | each piece of work is a file with a permanent id, and a session that stops leaves one page for the next |
| 3 | [Ideas](docs/ideas.md) | each idea is one file for life, with a dated entry for every result |
| 4 | [Two repositories](docs/two-repositories.md) | your plans and the reasons behind each decision in a private repository inside the public one |
| 5 | [The three lines](docs/three-lines.md) | each session ends its work with its state, where the result is and one question for you, and each question gets an id |
| 6 | [The dashboard](docs/dashboard.md) | one view in your browser of the sessions, the questions that need you, the tasks, the ideas and your documents |
| 7 | [Helpers and review](docs/helpers-and-review.md) | a critic, a verifier, a researcher and an analyst, and review matched to the stakes |

Pieces 1 to 4 are plain files that any agent can write. Pieces 5 to 7 come as a Claude Code plugin, an add-on that
Claude Code installs from this repository.

## What setup does to your project

- **It only adds.** It never moves, renames, rewrites or deletes a file that was there, and it makes no commit.
- **It asks first.** It installs nothing and changes no setting without your yes, and "no" is an answer to every piece.
- **It comes out again.** Ask a session to remove a piece: see [taking it out](docs/install.md#taking-it-out-again).

## What it needs

- Claude Code. The plugin (pieces 5 to 7) needs version 2.1.328 or later; it was built and tried with 2.1.332.
- For the plugin, Python 3.9 or newer as `python3`. Pieces 1 to 4 need nothing but your agent.
- macOS or Linux. Windows is not supported.
- git, for the two repositories piece only.

## Safety in five lines

Each line is a claim a test in `tests/` holds; [SECURITY.md](SECURITY.md) says the rest and the kit's limits.

- It reaches no host and sends no telemetry: nothing that could call out is imported outside the dashboard's server.
- It uses Python's standard library only: a test reads every import of the plugin's code.
- It reads a conversation's file only if you turn that on for the dashboard; of a reply it keeps the three lines' fields.
- The records stay out of git: the kit writes nothing while git lists a record file, unless git cannot be asked.
- The dashboard listens on this machine's loopback only and gives data only to a browser it signed in.

## More

- [Installing by hand](docs/install.md): the demo, the plugin's commands, what you type day to day, updating, removing.
- [Why it is set up this way](docs/why.md): the reason behind each piece, in one short read.
- An agent pointed at this repository starts at [AGENTS.md](AGENTS.md); [llms.txt](llms.txt) lists the files to read.
- [Contributing](CONTRIBUTING.md), the [changelog](CHANGELOG.md), and how to [report a security problem](SECURITY.md).

To cite the kit, use [CITATION.cff](CITATION.cff). Licence: MIT, in [LICENSE](LICENSE); the dashboard's fonts,
Geist, are under the SIL Open Font License 1.1, in [their folder](lib/hitw/dashboard/static/fonts/OFL.txt).
