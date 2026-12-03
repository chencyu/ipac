# Validating a Skill

This run establishes that the skill you edited is valid before your next edit: the validator finds no defect in it, and VS Code shows no diagnostic in the files you edited. You drive every step.

1. Run `python scripts/validate.py <skill directory>` with Python 3.8 or later, on the directory of the skill you edited, wherever it sits. The step is done when it prints `Clean: no defect.` Each `cue` it lists is a judgement left to you: its message says what to weigh, and you act on it or let it stand.
2. Read VS Code's diagnostics for each file you edited, and fix each; the validator does not check what they report.

A fix at either step is an edit to the skill, so the run starts again at step 1. It ends on a pass through both steps that changes nothing.
