**Their words:**

I want to animate the images in the Readme file. They are svg files so it wont be hard to animate them. For example two-sessions.svg should render box by box

**What I did:**

- I added CSS animations inside each README image, so they still work as plain `<img>` files on GitHub (no script needed). Each picture builds piece by piece, holds the full picture for about five seconds, fades out and starts again (a 12-second loop). With reduced motion turned on, or without CSS, the picture is simply all there.
- two-sessions.svg: Session 1's box, then You, then Claude, then the arrow, then the record box and its what/why/who/until one by one, then the second arrow, then Session 2's box, its question and the answer.
- banner.svg: the title, name and tagline come in, then the spoken agreement, the arrow, the record and its fields, and last the KEPT stamp drops on.
- jobs.svg: the six icons pop in one after another, each with its text.
- The with-without charts are generated, so I put the animation in `summarise.py` (rows come in one by one, bars grow from the left, then the n/N labels) and regenerated all five charts. I checked that only the animation changed, not the numbers.
- I rendered frames at several moments in headless Chrome and looked at each one; the finished frames match the old images. `./check` passes.
- I did not commit.

**Files changed:**

- docs/images/two-sessions.svg
- docs/images/banner.svg
- docs/images/jobs.svg
- docs/images/with-without.svg, with-without-opus.svg, with-without-sonnet.svg, with-without-haiku.svg, with-without-fable.svg
- solution/evals/compare/summarise.py

**Where it stands:**

Done, not committed. Waiting for them to look at the images on GitHub and say whether they want a loop or a single play, or different timing.
