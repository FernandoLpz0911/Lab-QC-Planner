# Design

Medical labs measure control samples with a known value next to patient samples. If a control comes out wrong, the patient results from that run are held until the problem is found. The hard part is deciding how far off is too far. Tight rules stop good runs all day. Loose rules let bad results reach patients.

This project checks control results against the usual rules, works out which rules a given test needs, and tries out patient results as an extra check.

## Why this problem

Westgard QC asked more than 1,280 labs about this in 2025 [1]:

- 52% stop a run whenever a control is more than 2 SD out, on every test they do.
- 75% simply repeat the control when it fails.
- Fewer than 9% watch patient results as an extra check.
- 33% have a control out of range every day. It was 23% in 2021.

These fit together. A 2 SD limit rejects about 9% of good runs with two controls and 18% with four [2]. When most alarms are false, people stop trusting them. The same groups who publish these numbers also publish the fix: pick rules for each test, based on how precise it is and how much error is allowed. The math for that is known, but it is usually found in paid software, spreadsheets or printed charts.

## What it does

Check results. Import a CSV of control results. Each result becomes a z-score: how many SDs it is from its target. The app draws a Levey-Jennings chart per control level, marks the runs that break a rule, and says whether it looks like random error or a shift.

Close problems. Bad runs in a row are one problem. It stays open until someone writes down what was wrong, what they did and their initials. US rules ask labs to document corrective actions [13], so all of it can be downloaded as a CSV.

Compare analyzers. US rules ask a lab that runs one test on several instruments to compare them twice a year [14]. The app shows the CV of each analyzer and how far their means are apart on a lot they all measured. Each analyzer has its own targets, rules history and problems.

Choose rules. Enter the allowable error, CV and bias of a test, and how many patients are tested between control runs. The app compares 21 options (7 rule sets, each with 2, 3 or 4 controls) and names the cheapest one that is good enough.

Watch patient averages. Upload past patient results of one test and an error to notice. The app compares 15 ways to average them and says how many results would pass before that error is noticed.

Report. One query gives the mean, CV and drift per test, level and month. It can be downloaded as CSV for Tableau or Power BI.

## The rules

They come from the multirule procedure Westgard and others published in 1981, as described on his site [3]:

- 1-3s: one control is more than 3 SD out. 1-2s, 1-2.5s and 1-3.5s work the same way.
- 2-2s: two in a row are more than 2 SD out on the same side, either two levels in one run or one level in two runs.
- R-4s: in one run, one control is above +2 SD and another below -2 SD.
- 4-1s: four in a row are more than 1 SD out on the same side.
- 10x: ten in a row are on the same side of the mean.

After a rejected run the simulation starts the history over, because the lab is supposed to fix the problem first. With real results the app does not assume that. Old runs keep counting until someone writes down a fix, so a shift that nobody fixed keeps being reported. A new lot of control material also starts over.

## How the planner decides

1. Sigma is (allowable error - bias) / CV [4]. It says how many SDs fit inside the allowable error.
2. The critical shift is sigma - 1.65 [5]. If the test moves by that much, 5% of patient results are outside the allowable error.
3. An option is good enough when it rejects at most 5% of good runs and catches the critical shift at least 90% of the time in the first run [6].
4. It must also allow the number of patients the lab wants between control runs. The limit is one wrong result expected to stay reported, for the worst size of shift. This is Parvin's MaxE(Nuf) idea [7][8].
5. Of the good ones, the planner picks the fewest controls, then the fewest false alarms. For the others it says which of these limits they miss.

Results can also spread out instead of shifting. The critical spread is sigma / 1.65, the number of times larger the SD may get [5]. The planner shows how often each option catches it, but does not require 90%. Rules catch this less often: Westgard reports about 43% to 73% with four controls for the cholesterol example below [6], and at sigma 4 none of the 21 options here reaches 90%.

For step 4, the shift starts at a random point between two control runs. When a run is rejected, the results since the last good run are corrected. So results only stay wrong if a control run passes while the shift is there. If Sk is the chance that the shift is still not caught after k runs, the patients affected are

    patients per run x (S1/2 + S2 + S3 + ...)

times how much the shift raises the share of bad results.

The rejection rates come from simulation, because rules like 4-1s look back over several runs and have no simple formula. The rates only depend on the rules, the number of controls and the size of the shift in SDs, not on the test. So they are simulated once (50,000 labs per number of controls), saved in `labqc/data/power.json`, and looked up after that. The page answers right away, and everyone gets the same answer.

## Patient averages

Controls are measured a few times a day, so a problem can sit between two runs for hours. Patient results come in all the time. If a machine starts reading 8% high, their average goes up by 8% too.

The method follows a 2019 study in a small lab [12]. It averages the last 5, 10, 25, 50 or 100 results. It can leave out the highest and lowest results first, so that a few very sick patients don't move the average. The limits are the lowest and highest average seen on normal days.

I changed two things. The study picked cutoffs by hand for each test, for example potassium above 6. Here the app leaves out nothing, 1% or 5% at each end, so it works for any test. And the limits come from the first half of the results while everything else is measured on the second half. Limits taken from the same results can't give a false alarm on them, which would look better than it is.

To measure speed, the app makes every result after some point too high or too low, and counts the results until the average leaves its limits. It does this from 200 starting points and takes the median. An alarm that would have come at the same moment anyway does not count. Without that check, an average that gives many false alarms looked like it noticed a 0.5% error. An average is good enough with at most 1 false alarm per 1,000 results, which is my choice, and when it notices both directions at least half of the time.

The answer is the best of 15 on the same data, so expect a real lab to do a little worse. Patients also differ by weekday and clinic, which the made-up results do not show.

Uploaded patient results are read once and not saved. Only the value column is used.

## How I know the numbers are right

The tests compare the simulation with exact math and with numbers other people published:

- Single-limit rules have an exact formula. The simulation is within 1 percentage point at every shift and spread, and within 2 for 1-2s.
- Published false rejection rates for 1-2s are 9%, 14% and 18% for 2, 3 and 4 controls [2]. The simulation gives 9%, 13% and 17%. The exact values are 8.9%, 13.0% and 17.0%.
- Westgard's worked cholesterol example (10% allowable, 2% bias, 2% CV) must catch a shift of 2.35 SD, or an SD 2.42 times larger [6]. The planner gives the same.
- His run size calculator gives 74 and 39 patients for 1-3s/2-2s/R-4s with two controls at sigma 4.28 and 4.02 [8]. The formula above gives 75 and 40 when, like the calculator, it only counts rules inside a run. That reading of the calculator is mine. The planner also looks back over earlier runs, so it gives 95 and 52.
- A 2025 study used 1-3s/2-2s/R-4s/4-1s with four controls for sigma 4 to 5, and found no rule good enough below 4 [9]. The planner picks the same rules at sigma 4 and nothing at 3.5.

There is one difference I could not explain. For three and four controls the same calculator gives larger run sizes (305 and 472 at sigma 4.28) than this formula (at most about 200 and 395). The page does not say how it counts those rules. The planner is the more careful of the two there.

The study on patient averages found that an error the size of the allowable one took a median of 7 to 86 results to notice, slowest for creatinine that reads too high [12]. The made-up results behave alike, but that is not a check, because I chose them. The counting itself is tested on steady results, where the right answer can be worked out by hand.

The rules are also written twice, once to be easy to read for real data and once to be fast for the simulation. A test checks that both agree on thousands of random runs.

## Choices

- Python and SQLite. A lab has a few thousand control results a year, so one file is enough.
- Two copies of the rules. Real data has missing controls and new lots, and the simulation needs millions of runs in seconds. One version for both would be hard to read.
- A bad import changes nothing. Every row is checked first, and the error names the line. Two different results for one level at one time are refused, because the app could only keep one.
- A run is every level measured within 30 minutes. Analyzers often write the levels a few minutes apart, and rules like R-4s need them together.
- Targets come from the first 20 results of a lot unless the lab gives its own. Those 20 are also checked against the target they set, which mostly finds large outliers.
- A saved fix can't be edited. It is a record of what someone said at the time.
- Every request opens its own database connection. With one shared connection, uploads at the same time could mix and lose rows. A test sends six at once.
- The database keeps a version number, and each change to its tables is a numbered file in `labqc/migrations`. An older file is updated when the app opens it.
- Allowable errors start from the CLIA limits in force since January 2025 [10]. A lab can type its own.

## What it does not do

- It is a learning project, not a medical device. A lab should not use it to release patient results.
- All results in it are made up. I have not tested it with data from a real lab.
- The answer and the number of patients per run are based on shifts in the average. Growing spread is only shown.
- It can't follow an old and a new lot of the same level measured at the same minute.
- Control material can act differently from patient samples. A difference between analyzers on controls has to be confirmed with patient samples run on both.
- There are no accounts, so initials are only what someone typed.
- It cannot know the bias. That has to come from proficiency testing or a peer group.
- US rules ask for two control levels per quantitative test [11], so plans with one control are left out.
- It assumes results follow a normal distribution.

## What could come next

- Combine controls and patient averages in one plan, so a lab could see if it can run fewer controls.

## Sources

1. Westgard QC, [The 2025 Global QC Survey](https://westgard.com/qc-applications/basic-qc-practices/2025-global-qc-survey.html)
2. Westgard QC, [QC - The Chances of Rejection](https://www.westgard.com/lessons/basic-qc-practices/lesson15full.html)
3. Westgard QC, [Westgard Rules](https://westgard.com/mltirule.htm). The original paper is Westgard, Barry, Hunt and Groth, Clinical Chemistry 1981;27:493-501. This project follows the web page, not the paper.
4. Westgard S, Bayat H, Westgard JO. [Analytical Sigma metrics: a review of Six Sigma implementation tools for medical laboratories](https://pmc.ncbi.nlm.nih.gov/articles/PMC6039161). Biochemia Medica 2018;28(2):020502.
5. Westgard QC, [Quality Planning Models - The Math](https://westgard.com/lessons/quality-management/lesson72.html)
6. Westgard QC, [Lesson 5: critical errors and the cholesterol example](https://www.westgard.com/lesson5.htm)
7. Yundt-Pacheco J, Parvin CA. [The impact of QC frequency on patient results](https://www.bio-rad.com/sites/default/files/2025-03/Q-1708-impact-QC-frequency-MLO0809.pdf). Medical Laboratory Observer, September 2008.
8. Westgard QC, [QC Frequency Calculator](https://www.westgard.com/qc-frequency-calculator.htm)
9. Costa-Pallaruelo M and others. [Refining quality control strategies in highly automated laboratories](https://hrcak.srce.hr/en/336528). Biochemia Medica 2025;35(3):030704.
10. Westgard QC, [2024 CLIA requirements](https://westgard.com/2024-clia-requirements.htm)
11. [42 CFR 493.1256(d)(3)(i)](https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-G/part-493/subpart-K/subject-group-ECFRc96daead380f6ed/section-493.1256)
12. Lukić V, Ignjatović S. [Optimizing moving average control procedures for small-volume laboratories](https://pmc.ncbi.nlm.nih.gov/articles/PMC6784424). Biochemia Medica 2019;29(3):030710.
13. [42 CFR 493.1282](https://www.ecfr.gov/current/title-42/chapter-IV/subchapter-G/part-493/subpart-K/subject-group-ECFRc96daead380f6ed/section-493.1282)
14. [42 CFR 493.1281](https://codes.findlaw.com/cfr/title-42-public-health/cfr-sect-42-493-1281/)
