# Journal 2 
> Task Decomposition, Incorporating Feedback, First Implementations

## Addressing Feedback
I have no feedback from my mentor asking me to adjust my problem statement.

## Project Decomposition
> With a decomposition of your project into reasonably sized tasks, explain why each task is something you can specify or explore through iteration with an AI. Place your decomposed tasks into an ordered work schedule, without dates. You may state that you're planning to work on one or two tasks in parallel. Explain why you chose this order. For example, are you starting with the simplest piece, or the one you are most excited about? Or, is there some piece that you think needs to be done before you can make progress on other pieces? Write a list of questions you’d like to discuss with your mentor.

I approached my problem decomposition by first defining a minimum viable product for my project. I've split the MVP into two categories, workflow and architecture, that allow me to fine tune and show proof-of-concept the project's core functionalities.  


### Architectural Tasks
Architecturally, I would focus on locally hosting the application and the data it generates. Future iterations could explore serverless hosting for the application, and offer users choices of where to pull and modify data from (various cloud storage platforms or their local device).  

I would also place AI-driven analysis features (ie coding videos and generating statistical insights) towards the end of my schedule, focusing first on making manual analysis more frictionless for researchers. In future iterations, the project may be hosted virtually.

## Workflow Tasks

scrape a video, load it into the platform, and record timestamped observations that consist of the user's notes and/or qualitative coding for themes in the content.  The platform should support re-importing projects after they are initially saved, as well as allow the user to export the data in some sort of spreadsheet. I particulalry specify spreadsheets as that is industry-standard for exporting information for reproducibility and additional analysis.

 As aforementioned in my first journal, a successful project would perform the following basic functions:

* *Collection*: scrape YouTube or TikTok videos into organized folders with their metadata, captions, and comments. Enable screenshots for selected timestamps.

* *Coding*: examine videos frame-by-frame. type out observations and tick labels to assign codes, organized in nested levels (for example, Humor > Dark humor).

* *Storage*: store all videos in folders and coding in CSV files on the user’s own device.

* *Analysis*: generate graphs of how codes connect, ie which codes appear together and a network of linked codes.


I would work through these tasks in order. Within a task, I might explore two small alternatives in parallel (for example, two interface sketches), but I would avoid building several major features at once.



1. **Define the minimum viable project and its success criteria.**  
   Write down the primary user, the one end-to-end research workflow the first version must support, and what can wait. For example, decide whether the first version needs one video source, local video files, or platform downloading; define what “frame-by-frame” means; and decide what a successful coding session must save.  
   **Why first:** The proposal combines collection, coding, storage, screenshots, and analysis. Deciding what must work for the class project prevents every feature from becoming a required first-version feature.  
   **How AI can help iteratively:** I can give an AI the proposal and ask it to turn it into user stories, acceptance criteria, and a list of open decisions. I can correct assumptions and ask it to revise the criteria until they match what I can demonstrate.

2. **Check feasibility and choose a first video-input approach.**  
   Compare using a video already on the device with collecting from YouTube or TikTok. Investigate available libraries, platform restrictions, and what metadata, captions, or comments are actually accessible. Choose one supported path for the first version and record what is out of scope.  
   **Why here:** The tool depends on being able to view a video reliably. Platform access and permitted use can be uncertain, so I should resolve that before designing the rest of the workflow around a downloader.  
   **How AI can help iteratively:** I can ask AI to identify candidate approaches, explain their tradeoffs, and help me make a small proof of concept. I should verify claims against current documentation and discuss platform, privacy, and research-use constraints with my mentor rather than treating AI output as authoritative.

3. **Design the local project structure and data format.**  
   Decide how a project, video, metadata, comments or captions (if supported), screenshots, timestamped observations, and nested codes relate. Define a simple format for saving and reopening a project, including a CSV export if that remains part of the deliverable. Try a sample project with a few annotations before committing to the format.  
   **Why here:** A stable data model supports the coding interface, persistence, and later analysis. Testing a small example now is less costly than changing formats after the interface is built.  
   **How AI can help iteratively:** I can describe a sample research session and ask AI to propose a schema and example records. I can then ask it to test the schema against edge cases—such as multiple codes on one observation or a nested code—and revise it with explicit examples.

4. **Build the simplest usable video-viewing and annotation workflow.**  
   Implement opening a supported video, seeking or stepping through it, recording an observation at a timestamp, and assigning one or more codes. Start with a flat list of codes if that is enough to test the workflow; add nested levels such as “Humor > Dark humor” once the basic interaction works.  
   **Why here:** This is the central research activity in the proposal. A working vertical slice will reveal practical interface and timestamp issues earlier than building collection and visualizations separately.  
   **How AI can help iteratively:** I can ask AI to help break the interface into small components, implement one interaction at a time, and generate sample cases. I can test each change myself and give AI specific failures or usability feedback to address.

5. **Save, reopen, and export a coding session.**  
   Persist the project on the user’s device, reopen it without losing annotations, and export the relevant data to CSV. Include clear handling for missing or moved video files and check that exported timestamps and code names match what was entered.  
   **Why here:** Local storage and replicable outputs are core promises of the proposal, not optional polish. They should be verified before analysis depends on the saved data.  
   **How AI can help iteratively:** I can ask AI to help implement a small save/load cycle and generate tests for round-tripping sample annotations. I can compare the saved file and CSV with known examples and use any mismatch to refine the requirements.

6. **Add one collection feature, if it is feasible and permitted.**  
   Based on the earlier feasibility check, add a narrowly scoped way to bring a video and any accessible metadata into a project. If direct platform downloading is not suitable for the first version, support importing a local video and entering metadata manually rather than letting collection block coding.  
   **Why here:** Coding and storage can already be demonstrated independently. This keeps platform-specific work from holding the whole project hostage and gives me a useful fallback.  
   **How AI can help iteratively:** I can ask AI to compare the chosen import options and help implement one small path, then test it with permitted sample material. I can also use AI to draft user-facing explanations of what is and is not collected, and verify those explanations against the actual behavior.

7. **Add screenshots for selected timestamps, if time allows.**  
   Let the user capture a frame from the open video and save it alongside the project with its timestamp. Confirm that the screenshot remains associated with the right video and annotation after reopening.  
   **Why here:** Screenshots extend the timestamped coding workflow but are not required to prove that observations and codes can be recorded and saved. They fit naturally after video viewing and project storage work.  
   **How AI can help iteratively:** I can ask AI to help define the expected behavior and implement the capture-and-save interaction in small steps. I can test it at known timestamps and ask AI to help diagnose discrepancies without relying on it to judge the research interpretation.

8. **Create a basic code co-occurrence analysis.**  
   Use saved annotations to count which codes appear together, then show the results in a straightforward table or graph. Define exactly what counts as “together” (for example, codes on the same observation) before interpreting the visualization.  
   **Why here:** Analysis depends on reliable saved data and a clear definition of the relationship being shown. A simple, explainable result is a better first target than a complex network visualization.  
   **How AI can help iteratively:** I can provide small example annotations and ask AI to derive expected counts, then use those as test cases. I can iterate on a graph only after checking that its underlying counts are correct and understandable.

9. **Test the complete workflow and prepare a demonstration.**  
   Run through the chosen workflow from opening or importing a video to coding, saving, reopening, exporting, and viewing the analysis. Fix issues that interrupt this path, document limitations, and prepare a short demonstration using material I am allowed to use.  
   **Why last:** End-to-end testing checks that the pieces work together and helps me prioritize fixes based on the actual project goals rather than adding new features at the end.  
   **How AI can help iteratively:** I can ask AI to turn the success criteria into a test checklist, generate test data, and review the documentation for gaps. I should run the tests and make the final judgment about whether the demonstrated behavior meets the criteria.

## Why I chose this order

I am starting with scope and feasibility rather than the visually exciting graph because the proposal has several substantial parts and platform collection may have constraints outside my control. The data format and core coding workflow come next because they are prerequisites for reliable storage, screenshots, and analysis. I would keep the first implementation focused on one complete, local workflow, then add collection and visual features when that foundation works. This order gives me something useful to demonstrate even if a platform integration or the graph takes longer than expected.

## Questions to discuss with my mentor

- Which single end-to-end workflow would best demonstrate the project’s value within the course timeline?
- Should the first version focus on importing local videos, or is downloading from one platform important enough to make it an early requirement?
- Are there platform terms, copyright, privacy, or research-ethics requirements I should resolve before collecting videos, comments, or captions?
- What should “frame-by-frame” mean for this project: stepping by individual frames, seeking by a short interval, or another interaction?
- What is the most useful first coding structure for the researchers I am designing for: nested codes, multiple codes per observation, or both?
- Is CSV an appropriate primary format for the project’s coding data, or should I use another local format and offer CSV as an export?
- What would count as adequate replicability for this project, especially if a video is later unavailable or cannot be redistributed?
- Which analysis result would be most useful and defensible for a first version, and how should “codes appear together” be defined?
- What accessibility and usability expectations should I include for a research tool used during long coding sessions?
- Which feature should I cut first if implementation or testing takes longer than expected?
