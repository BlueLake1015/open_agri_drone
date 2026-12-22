---
title: BC_PCB Dev-Kit Assembly
sidebar_label: BC_PCB Dev-Kit Assembly
tags: [pcb]
---

# Project Quiver Dev-Kit BC PCB Assembly Manual

This manual will help with the Project Quiver BC PCB (Battery Connector PCB) assembly process.

:::warning
This is not a final version of this document. The given instructions will give a general guide on the assembly process. Assembly should only be carried out by an experienced worker with experience in SMD soldering and the appropriate equipment. If you need this PCB fully assembled please contact the Project Quiver team.
:::

This PCB can be ordered (almost) fully assembled from the respective PCB manufacturer (e.g. JLCPCB). There are several parts that are normally not in stock at the PCB manufacturer and need to be sourced from one of the large electronic component distributors by the PCB manufacturer. This means that the production time for a finished PCB is around 3 weeks.

:::warning
**Hold board fabrication and J9/J10 assembly.** The active layout specifies 1.20 mm drills. The [Molex drawing SD-46437-9000](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/464/46437/464379210_sd.pdf) specifies compliant pins and 1.02 ± 0.05 mm plated holes. The [product specification, section 7.1](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/productspecificationpdf/464/46436/PS-46436-100-001.pdf#page=17) distinguishes tin plating and OSP finish. The board file leaves the finish unspecified. Confirm the selected connector revision, finished hole tolerances, board stack and termination process with the supplier and fabricator. A CAD drill value alone cannot establish finished hole size.
:::

The manual soldering of the circuit board can be done with the help of this interactive BOM which is stored in the respective GitHub folder of this PCB (it is not recommended):

## Interactive BOM

Open the interactive BOM: [Quiver_PT3_BC_PCB_V0.1_ibom.html](pathname:///docs/project-quiver/Archive/PT3-Assembly-Guides/PCB-assembly/assets/Quiver_PT3_BC_PCB_V0.1_ibom.html)

![alt text](../Assembly-Guides/assets/images/PCBs/BC1.jpg)


This is an HTML file that opens in the browser. On the left side is the parts list and on the right side are the views for the front and back of the circuit board. It will help to put the components in the right place.

It is essential to use a PCB stencil to place the solder paste in the right places. A reflow oven or a hot air blower (temperature and airflow controllable) should be used for the soldering process.

### View on the top side of this PCB:

![alt text](../Assembly-Guides/assets/images/PCBs/BC2.jpg)


### View on the bottom side of this PCB:

![alt text](../Assembly-Guides/assets/images/PCBs/BC3.jpg)


## Additional Steps

**1. Adding the Molex battery connector (J9, J10):**

The [Molex six-circuit drawing](https://www.molex.com/content/dam/molex/molex-dot-com/products/automated/en-us/salesdrawingpdf/464/46437/464379201_sd.pdf) lists 46436-9206 and 46562-9206 as mates for 46437-9206. The [Tattu 4.0 Molex listing](https://gensace.de/products/tattu-4-0-30000mah-53-2v-35c-14s1p-lipo-battery-pack-with-molex-plug) uses SKU TA430K14S35MHV and calls the discharge connector 46562-2657. Arrow describes that identifier as a combined assembly in the [PT2 report](../../Engineering-Reports/PT2-Engineering-Report.md), which covers a Tattu 3.5. Obtain the revision drawing for the 4.0 pack before assuming a common mating datum.

The December 2025 guide describes two 46437-9206 modules and left and right guides from a donor identified as `464379-301`. [Molex 464379301](https://www.molex.com/en-us/products/part-detail/464379301) is a one-circuit plug with side guides. Compatibility of the removed guides with the proposed assembly and the suggested manual soldering process are unverified. Keep these steps on hold until the connector review is complete.

The 3320 STEP identifies both modified guide bodies under product
`0464379306`. [Molex 464379306](https://www.molex.com/en-us/products/part-detail/464379306)
has a different identifier from the donor above. This identifies the CAD
source only. Confirm the guide dimensions and revision with the supplier.
The two modified guide bodies intersect both the mount and battery models.

**2. Installation of the heatsink:**

The heatsink must be attached to the PCB for the PCB to function properly. The heat sink is in direct contact with the frame of the drone and ensures that the power MOSFETs are well cooled.

   - Gap filler: Arctic TP-3 thermal pad: [https://www.arctic.de/TP-3/ACTPD00057A](https://www.arctic.de/TP-3/ACTPD00057A)
   - Nylon spacers: McMaster 99072A104
   - Screws: McMaster 92125A090
   - Washers: McMaster 95610A011
   - Nuts: McMaster 90591A270

   Please secure the screws of the heatsink with Loctite.

Picture: Thermal pad area and nylon spacer location

Picture: Screwed down heatsink


**3. Installation of the fuse:**

An AMX-200 fuse needs to be mounted between J7 and J8. Please use Loctite to secure the screws.

Example screws: McMaster 98093A213
