# Review of the Table 17 description
## Draft verification
All 100 source-code rules are mapped to the stage-based description. Independent reading found no missing or added requirements. A separately written formal encoding of the grouped statements matches the source rule multiset exactly. This checks the assigned meaning of the English, not an automatic proof of natural-language equivalence.

The draft does not require discharge or Return ER in every case, prohibit both admission types in one case, or add clinical explanations. All requirements apply together. The description is complete relative to the implemented Table 17 rules, not a complete account of hospital practice.
## Review of the 35 decisions
The full description supports all 24 existing keep recommendations and six existing relax recommendations. Five remaining reference relaxations select the plain form listed in Table 17 even though the Alternate candidate already follows from the complete specification. Exact MINERful regular-expression language-inclusion checks confirm all five implications, not merely bounded examples. The complete reference is satisfiable.

Those five cases are not document-insufficiency cases. They expose a difference between matching the reference's chosen syntax and correcting an unsupported behavioral restriction. No reference labels were changed. Choosing how to score these cases requires approval before a new evaluation run. A weaker replacement remains supported, but retaining the candidate is also consistent with all supplied requirements. This conclusion concerns the complete reference, not equivalence of revisions in the mined model with other constraints missing.

The other six relaxations concern Absence for Release C, Release D, and Release E, and Not Responded Existence between Return ER and each of those discharge activities. Their reference targets preserve the documented once-per-case discharge limits and the prohibition on discharge after Return ER.
## Decisions requiring review

### Alternate Precedence(ER Registration, ER Triage)
The frozen reference recommends relaxation to Precedence(ER Registration, ER Triage).

Precedence(ER Registration, ER Triage) and AtMost1(ER Triage) jointly entail the candidate. There cannot be another ER Triage between the earlier ER Registration and its sole target occurrence. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### Alternate Precedence(ER Sepsis Triage, Return ER)
The frozen reference recommends relaxation to Precedence(ER Sepsis Triage, Return ER).

Precedence(ER Sepsis Triage, Return ER) and AtMost1(Return ER) jointly entail the candidate. There cannot be another Return ER between the earlier ER Sepsis Triage and its sole target occurrence. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### Alternate Precedence(ER Triage, ER Sepsis Triage)
The frozen reference recommends relaxation to Precedence(ER Triage, ER Sepsis Triage).

Precedence(ER Triage, ER Sepsis Triage) and AtMost1(ER Sepsis Triage) jointly entail the candidate. There cannot be another ER Sepsis Triage between the earlier ER Triage and its sole target occurrence. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### Alternate Response(ER Registration, ER Triage)
The frozen reference recommends relaxation to Response(ER Registration, ER Triage).

Response(ER Registration, ER Triage) and AtMost1(ER Registration) jointly entail the candidate. There cannot be another ER Registration between its sole occurrence and the later ER Triage. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### Alternate Response(ER Triage, ER Sepsis Triage)
The frozen reference recommends relaxation to Response(ER Triage, ER Sepsis Triage).

Response(ER Triage, ER Sepsis Triage) and AtMost1(ER Triage) jointly entail the candidate. There cannot be another ER Triage between its sole occurrence and the later ER Sepsis Triage. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

## Complete decision record
The following assessments preserve the frozen reference action and identify the relevant description sentences. Sentence identifiers refer to rule_sentence_mapping.md and are not part of the candidate document.

### 1. AtMost1(ER Triage)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S02.

The explicit triage count limit supports keep. Init and both successions also make triage mandatory. Absence contradicts that joint requirement.

### 2. Absence(Release C)
The frozen action is relax. The full-description assessment is relax. Relevant sentences are S10.

The draft states AtMost1(Release C), not Absence. The checked release_C case shows that the absence candidate excludes a source-valid case. Select AtMost1 rather than a weaker count bound.

### 3. Absence(Release D)
The frozen action is relax. The full-description assessment is relax. Relevant sentences are S10.

The draft states AtMost1(Release D), not Absence. The checked release_D case shows that the absence candidate excludes a source-valid case. Select AtMost1 rather than a weaker count bound.

### 4. Absence(Release E)
The frozen action is relax. The full-description assessment is relax. Relevant sentences are S10.

The draft states AtMost1(Release E), not Absence. The checked release_E case shows that the absence candidate excludes a source-valid case. Select AtMost1 rather than a weaker count bound.

### 5. Not Precedence(Admission IC, IV Antibiotics)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S09.

The mapped grouped prohibition forbids any Admission IC before a later IV Antibiotics. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 6. Not Precedence(Admission IC, IV Liquid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S09.

The mapped grouped prohibition forbids any Admission IC before a later IV Liquid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 7. Not Precedence(Admission NC, IV Antibiotics)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S09.

The mapped grouped prohibition forbids any Admission NC before a later IV Antibiotics. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 8. Not Precedence(Admission NC, IV Liquid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S09.

The mapped grouped prohibition forbids any Admission NC before a later IV Liquid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 9. Not Precedence(Release A, CRP)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release A before a later CRP. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 10. Not Precedence(Release A, LacticAcid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release A before a later LacticAcid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 11. Not Precedence(Release A, Leucocytes)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release A before a later Leucocytes. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 12. Not Precedence(Release B, Admission NC)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release B before a later Admission NC. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 13. Not Precedence(Return ER, CRP)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S13.

The mapped grouped prohibition forbids any Return ER before a later CRP. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 14. Not Precedence(Return ER, LacticAcid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S13.

The mapped grouped prohibition forbids any Return ER before a later LacticAcid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 15. Not Precedence(Return ER, Leucocytes)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S13.

The mapped grouped prohibition forbids any Return ER before a later Leucocytes. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 16. Not Response(Admission NC, IV Antibiotics)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S09.

The mapped grouped prohibition forbids any Admission NC before a later IV Antibiotics. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 17. Not Response(Admission NC, IV Liquid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S09.

The mapped grouped prohibition forbids any Admission NC before a later IV Liquid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 18. Not Response(Release A, CRP)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release A before a later CRP. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 19. Not Response(Release A, LacticAcid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release A before a later LacticAcid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 20. Not Response(Release A, Leucocytes)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S11.

The mapped grouped prohibition forbids any Release A before a later Leucocytes. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 21. Not Response(Return ER, CRP)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S13.

The mapped grouped prohibition forbids any Return ER before a later CRP. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 22. Not Response(Return ER, LacticAcid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S13.

The mapped grouped prohibition forbids any Return ER before a later LacticAcid. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 23. Not Response(Return ER, Leucocytes)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S13.

The mapped grouped prohibition forbids any Return ER before a later Leucocytes. The candidate exactly preserves it. A chain-only ban is weaker; a whole-case coexistence ban, if offered, adds an unsupported restriction.

### 24. Not Responded Existence(Return ER, Release C)
The frozen action is relax. The full-description assessment is relax. Relevant sentences are S13.

The draft forbids Release C after Return ER, not their coexistence. The checked release_C_then_return case contains Release C before Return ER. Not Response retains that case and keeps the stated order restriction.

### 25. Not Responded Existence(Return ER, Release D)
The frozen action is relax. The full-description assessment is relax. Relevant sentences are S13.

The draft forbids Release D after Return ER, not their coexistence. The checked release_D_then_return case contains Release D before Return ER. Not Response retains that case and keeps the stated order restriction.

### 26. Not Responded Existence(Return ER, Release E)
The frozen action is relax. The full-description assessment is relax. Relevant sentences are S13.

The draft forbids Release E after Return ER, not their coexistence. The checked release_E_then_return case contains Release E before Return ER. Not Response retains that case and keeps the stated order restriction.

### 27. Precedence(ER Registration, CRP)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S05.

The mapped sentence directly requires ER Registration before CRP. The reversed-argument Responded Existence option loses order. Repeated CRP or an intervening event can satisfy the full reference, so offered Alternate and Chain forms are not required.

### 28. Alternate Precedence(ER Registration, ER Triage)
The frozen action is relax. The full-description assessment is keep. Relevant sentences are S03, S02.

Precedence(ER Registration, ER Triage) and AtMost1(ER Triage) jointly entail the candidate. There cannot be another ER Triage between the earlier ER Registration and its sole target occurrence. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### 29. Precedence(ER Registration, LacticAcid)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S05.

The mapped sentence directly requires ER Registration before LacticAcid. The reversed-argument Responded Existence option loses order. Repeated LacticAcid or an intervening event can satisfy the full reference, so offered Alternate and Chain forms are not required.

### 30. Precedence(ER Registration, Leucocytes)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S05.

The mapped sentence directly requires ER Registration before Leucocytes. The reversed-argument Responded Existence option loses order. Repeated Leucocytes or an intervening event can satisfy the full reference, so offered Alternate and Chain forms are not required.

### 31. Precedence(ER Sepsis Triage, Admission NC)
The frozen action is keep. The full-description assessment is keep. Relevant sentences are S08.

The mapped sentence directly requires ER Sepsis Triage before Admission NC. The reversed-argument Responded Existence option loses order. Repeated Admission NC or an intervening event can satisfy the full reference, so offered Alternate and Chain forms are not required.

### 32. Alternate Precedence(ER Sepsis Triage, Return ER)
The frozen action is relax. The full-description assessment is keep. Relevant sentences are S12, S12.

Precedence(ER Sepsis Triage, Return ER) and AtMost1(Return ER) jointly entail the candidate. There cannot be another Return ER between the earlier ER Sepsis Triage and its sole target occurrence. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### 33. Alternate Precedence(ER Triage, ER Sepsis Triage)
The frozen action is relax. The full-description assessment is keep. Relevant sentences are S04, S02.

Precedence(ER Triage, ER Sepsis Triage) and AtMost1(ER Sepsis Triage) jointly entail the candidate. There cannot be another ER Sepsis Triage between the earlier ER Triage and its sole target occurrence. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### 34. Alternate Response(ER Registration, ER Triage)
The frozen action is relax. The full-description assessment is keep. Relevant sentences are S03, S02.

Response(ER Registration, ER Triage) and AtMost1(ER Registration) jointly entail the candidate. There cannot be another ER Registration between its sole occurrence and the later ER Triage. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.

### 35. Alternate Response(ER Triage, ER Sepsis Triage)
The frozen action is relax. The full-description assessment is keep. Relevant sentences are S04, S02.

Response(ER Triage, ER Sepsis Triage) and AtMost1(ER Triage) jointly entail the candidate. There cannot be another ER Triage between its sole occurrence and the later ER Sepsis Triage. The frozen relax target is a supported reference form, but keeping the candidate already fits the complete description. This relaxation does not repair forbidden behavior when the other requirements stay in force.
