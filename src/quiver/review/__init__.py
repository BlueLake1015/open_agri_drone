"""Static checks over the CAD, the boards, the harness and the parts list.

Each module here reads checked sources and writes a record under
`verification/baselines/` that a later run is compared against. Passing means
the files still agree with what was recorded, not that the hardware works.
"""
