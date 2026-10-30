# Journal 2
*Task Decomposition, Incorporating Feedback, First Implementations*

[**Demo Video: Task C1 (implement scrapers)**](https://drive.google.com/drive/folders/1MCT14ldfRnEBWVo0R3iTWPZsgTYsDrK_?usp=sharing)

## Addressing Feedback
I have no feedback from my mentor asking me to adjust my problem statement.

## Project Decomposition

I split my project into three phases: foundational architectural planning and exploration, MVP implementation, and post-MVP iterations. Architectural planning would help me keep my designs modular enough to conveniently iterate from my MVP to my post-MVP implementations.  It would also help me find compelling packages and tools to build the project earlier on in the process.

The minimum viable product implementation for my project would be planned in high fidelity during the architectural phase, and show proof-of-concept for the project's core functionalities. I have also defined more open-ended tasks for iterating post-MVP, which largely include brainstorming feasible extensions for the project as I build the MVP.  These ideation tasks help me explore and document  alternatives in parallel (eg two interface sketches) while avoiding building several major features at once. 

## Phase 1: Foundation

| Task | Think about | Build | AI Uses|
|---|---|---|---|
| **F1** Hosting decisions | Local vs. serverless tooling I'd want to use; privacy | Doc with research; include all tradeoffs and final decision on MVP tools.| AI argues each option, can help me spin up quick + cheap prototypes that best evolve from MVP to post-MVP  |
| **F2** Data model |What does a recorded observation look like? Are we storing everything in a single file?  Nested codes? IDs vs. paths? | Schema(s), folder template, data I can export v import, sample data | AI finds edge cases and generates sample schemas |
| **F3** Storage layer | Basic local file formats. Popular platforms users may want in future | `storage` module, config, tests | Can perform lit review on common data storage methods, verify my plans |
| **F4** App skeleton | Stack/how to modularize frontend/backend | Diagram + brief writeup | Compare two AI-suggested stacks |

## Phase 2: Core pipeline (MVP)

| Task | Think about | Build | AI Uses |
|---|---|---|---|
| **C1** Collection | Graceful failures, load minimizing for API queries | YouTube & TikTok scraper / scraping wrapper, data organization logic | AI writes it, I manually test with videos of interest |
| **C2** Basic player, basic codes, and notes | Ideal layout for basic UI | Video player in-app (includes screenshotting and easy stop/play features), code labelling feature, user-written notes  |Generating basic UI ideas |
| **C3** Nested codes | UI for complex coding settings, Tree navigation,| Updated settings tab, nested code functionality | UI brainstorming |
| **C4**|  N/A | Export/Save/re-import | AI implements/test, I manually check and brainstorm edge cases
| **C5**| Valuable visuals| 2-3 visualization types | implements/tests, researches visualization literature for UI ideas (ie data story, dashboard, etc.)

## Phase 3: Adaptive iteration
**Note:** These steps are iterative rather than one-off.

| Task | Think about | Build | AI Uses |
|---|---|---|---|
| **E1** Ideation checkpoint | Documented decisions for MVP; time left | Mini MVP for iteration, one-paragraph spec | AI synthesizes past docs, ranks ideas by time/uniqueness |
| **E2** | Same qs in architecture phase | Mini MVP| Small enough to specify and iterate |



## Task order
I ordered/clustered the tasks by size, dependency, and risk. It also shapes the documentation to track my goals and see how my research/prompting/decision-making skills evolve.

| Step | Tasks | Why |
|---|---|---|
| 1 | F1 + F2 together | basic foundations, don't block each other|
| 2 | F3 +  F4 | determine concrete tooling |
| 3 | C1 | scraping is riskiest core feature, start it early |
| 4 | C2, then C3 | nested codes must be supported in final storage structure |
| 5 | C4 + C5 together | close MVP with persistence and exporting |
| 6 | E1 <-> E2 | use documentation from prev steps to build quickly/decisively |



## Questions for my mentor

1. Is the architectural planning too front-loaded considering how iterative AI coding is?
2. Does the post-ideation plan make sense given I'm planning on heavily documenting design decisions/tradeoffs during MVP development?
3. Does my plan need to be any more specific in terms of features? 