# PT3 validation plan

**Release status remains HOLD.** These are evidence requests. There is no
physical test result for this configuration. Store the configuration ID,
supplier revision, calibrated equipment, procedure, acceptance basis, raw
results, reviewer and date together. An empty field means unknown.

## Hardware evidence

| Review | What the digital study covers | Evidence needed before closing |
| --- | --- | --- |
| Battery and connector | Case, guide, board and mount intersections identified | Pack SKU, dimensioned case and connector drawings, guide revision, mating datum, mechanical retention and inspection results |
| Battery PCB | Nominal drill positions and layout identified | Approved termination process, finish, measured finished holes, plating and connector qualification |
| Main board | Seven component positions evaluated in two assumed configurations | Confirmed component models, connector engagement, assembly inspection, thermal and electrical measurements |
| Harnesses | Schematic endpoints, kit lengths and terminal records | Harness drawings from both connector views, verified wire and insulation specs, crimp and continuity records |
| Structure | Nominal contacts and a reduced fixture study | Material and joint data, tolerance drawings, fastener engagement, static and dynamic testing, fatigue evidence |
| Electronics | Circuit arithmetic and nominal library checks | Power integrity, fault isolation, temperature, vibration, environmental and electromagnetic compatibility evidence |
| Firmware and radio | Build comparison, disarmed desktop readback | Target-specific hardware, controller and device compatibility records, independent safety review, authorized test evidence |
| Integration | Digital models and estimated partial mass | Measured complete mass, balance, configuration traceability and approved ground and flight test records |

## Agricultural application requirements

The Dev-Kit has no verified agricultural equipment installation. The deployment
country, equipment model, substances, environmental limits and working configuration
remain unspecified. Keep these questions open for the intended operator and
equipment suppliers.

| Area | Required evidence | Current status |
| --- | --- | --- |
| Intended use | Location, agricultural task, equipment identity, operating limits, site restrictions and responsible operator | Unspecified |
| Equipment compatibility | Equipment supplier's installation limits, loaded and empty mass properties, support loads, power demand and failure behavior | No equipment selected |
| Environmental protection | Sealing and corrosion evidence for the actual connectors, joints and complete integrated configuration | Unverified |
| Material compatibility | Exact materials, supplier compatibility statements for the intended substances and cleaning products, relevant labels and safety data sheets | Unverified |
| Maintenance | Approved cleaning and storage instructions, contamination controls, inspection intervals, replacement criteria and service records | Pending equipment selection |
| Loss of control or containment | Independent hazard review, containment evidence, verified shutdown behavior and documented response procedures | Unverified |
| Authorization | Applicable aviation and agricultural permissions and restrictions for the exact location, operator and product | Jurisdiction unknown |
| Field acceptance | An authorized assessment plan with defined criteria, environmental records, anomaly tracking and independent sign-off | No tests performed |

The [FAO pesticide registration toolkit](https://www.fao.org/pesticide-registration-toolkit/registration-tools/risk-mitigation/inventory-of-risk-mitigation-measures/mitigation-measures/do-not-authorize-aerial-applications/en/)
is a reference for reviewing product restrictions. For a US project, the
[FAA agricultural operations page](https://www.faa.gov/uas/advanced_operations/dispensing_chemicals)
is a starting point for the aviation review. No jurisdiction or authorization
has been assumed.

## Record template

| Configuration and revision | Test or requirement | Acceptance basis | Evidence location | Reviewer and date | Disposition |
| --- | --- | --- | --- | --- | --- |
| | | | | | Open |
