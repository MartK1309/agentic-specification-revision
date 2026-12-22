# Care-protocol rewrite review
The rewrite changes presentation only. The active prompt, labels, and grounding documents are unchanged. The formal draft is preserved as candidate_description.md. The new agent-facing draft is care_protocol_description.md.

All 100 source rows retain a passage mapping. Each passage was read against the earlier verified meaning. Exactly-once registration and triage follow from the combined source requirements. Conditional wording preserves optional infusion treatment, discharge, and return. Neither an admission choice exclusive between normal and intensive care nor a mandatory discharge before Return ER was introduced. Categories in the discharge and return paragraphs refer to the activities named in earlier sections. No reference-table information, evaluation instructions, or Alternate-specific guidance enters the agent-facing document.

This is a synthesized care-protocol style, not a claim that the text is an authentic hospital protocol. Staff and record wording is presentational. The earlier exact language checks establish the source implications, not automatic verification of this new English wording. The five reference-form disagreements remain unchanged.

## Passage mapping

### S01 Registration and triage
Staff open the patient record with ER Registration when the patient arrives. This is the first entry in the process.

Source rows 1.

### S02 Registration and triage
Registration is completed once. The general triage form and the sepsis triage form are each completed once for that case and are not repeated.

Source rows 2, 3, 4.

### S03 Registration and triage
Every registered patient goes through general triage, recorded as ER Triage. Before starting the form, staff check that registration is already in the record.

Source rows 13.

### S04 Registration and triage
General triage is followed by sepsis screening, recorded as ER Sepsis Triage. Staff complete this screening for every patient who has undergone general triage, using the completed general triage form as a prerequisite.

Source rows 14.

### S05 Laboratory tests
The laboratory entries are CRP, Leucocytes, and LacticAcid. Before recording any of these results, staff check that the patient has been registered.

Source rows 15, 16, 17.

### S06 Treatment and admission
Before giving IV Liquid or IV Antibiotics, staff check that the sepsis screening has been completed.

Source rows 18, 19.

### S07 Treatment and admission
When infusion treatment is given, it includes both IV Liquid and IV Antibiotics. Each is given once within the case, without a repeat administration.

Source rows 5, 6, 23.

### S08 Treatment and admission
Admission to normal care is recorded as Admission NC, and admission to intensive care as Admission IC. Before either admission, staff check that the sepsis screening has been completed.

Source rows 20, 21.

### S09 Treatment and admission
The infusion treatment belongs before admission. Once the patient has been admitted to normal or intensive care, no further IV Liquid or IV Antibiotics is given within that case.

Source rows 24, 25, 26, 27.

### S10 Discharge
When a discharge is recorded, staff use one of five codes, Release A, Release B, Release C, Release D, or Release E. The selected code is entered once. A second discharge code, whether the same or a different one, is not entered in that case.

Source rows 8, 9, 10, 11, 12, 41, 42, 43, 44, 45, 46, 47, 48, 49, 50, 51, 52, 53, 54, 55, 56, 57, 58, 59, 60.

### S11 Discharge
After the discharge entry, the case receives no further sepsis screening, infusion treatment, laboratory results, or admissions to normal or intensive care.

Source rows 61, 62, 63, 64, 65, 66, 67, 68, 69, 70, 71, 72, 73, 74, 75, 76, 77, 78, 79, 80, 81, 82, 83, 84, 85, 86, 87, 88, 89, 90, 91, 92, 93, 94, 95, 96, 97, 98, 99, 100.

### S12 Return to the emergency ward
A return to the emergency ward is recorded as Return ER. Before adding this entry, staff check that the case contains the completed sepsis screening. The return entry is made once and is not repeated within the case.

Source rows 7, 22.

### S13 Return to the emergency ward
After the return entry, staff add no further sepsis screening, infusion treatment, laboratory results, admissions to normal or intensive care, or discharge codes to that case.

Source rows 28, 29, 30, 31, 32, 33, 34, 35, 36, 37, 38, 39, 40.
