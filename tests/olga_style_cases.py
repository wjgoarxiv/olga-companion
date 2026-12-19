"""Small synthetic cases laid out the way OLGA itself writes a .genkey.

Every name and number here is made up. What is copied from OLGA is the layout only: CRLF, lists
and values continued over a "\\" line break, pipe names with a hyphen or a space, the same pipe
name in two flowpaths, closed ends fed by a mass source and a reservoir, and end times in d or h.
"""

from __future__ import annotations

_HEAD = """\
!**************************************************************************************
! Generated with OLGA version 2022.1.0
!**************************************************************************************
OPTIONS STEADYSTATE=OFF, COMPOSITIONAL={compositional}, FLASHMODEL=HYDROCARBON, \\
        FLOWMODEL=OLGA
CASE TITLE="{title}"
FILES {files}
INTEGRATION ENDTIME={end_time}, MAXDT=1 s, MINDT=0.001 s, STARTTIME=0 s, DTSTART=0.001 s
TREND DTPLOT=60 s
PROFILE DTPLOT=1800 s
OUTPUT DTOUT=3 h

TABLE LABEL="Choke A", POINT=(0, 0, 50, 10, 100, 25), XVARIABLE=OPEN %, YVARIABLE=CV
MATERIAL LABEL="Steel-1", CAPACITY=470 J/kg-C, CONDUCTIVITY=45 W/m-C, DENSITY=7850 kg/m3
WALL LABEL=MadeUpW, THICKNESS=(5, 5, \\
        10) mm, MATERIAL=("Steel-1", "Steel-1", \\
        "Steel-1")
LINEAR LABEL=Ipr, TIME=0 s, MODELOPTION=MASS, A=0 kg/s, B=2E-06 kg/s-Pa

"""

_LINE = """\
NETWORKCOMPONENT TYPE=FLOWPATH, TAG=FLOWPATH_1
 PARAMETERS LABEL="Sea Line"
 BRANCH FLUID="FLUID-X"
 SOURCE LABEL=FEED, TIME=0 s, SOURCETYPE=MASS, PIPE="Pipe-1", SECTION=1, TEMPERATURE=15 C, \\
        MASSFLOW=123456.7 kg/h, FEEDNAME=Feed, FEEDMASSFLOW=123456.7 kg/h
 VALVE LABEL="Choke A", MODEL=HYDROVALVE, PIPE="Pipe-14", SECTIONBOUNDARY=2, \\
        TABLE="Choke A", PHASE=LIQUID
 GEOMETRY LABEL="GEOMETRY-1", XSTART=0 m, YSTART=0 m
 INITIALCONDITIONS TEMPERATURE=15 C, INPRESSURE=80 bara, OUTPRESSURE=78.5 bara, \\
        VOIDFRACTION=0 -
 HEATTRANSFER LABEL="To Water", PIPE=("Pipe-1", "Pipe-14", RISER, \\
        "RISER BASE"), HOUTEROPTION=WATER, TAMBIENT=4 C
 PIPE ROUGHNESS=0.05 mm, LABEL="Pipe-1", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(120, \\
        180) m, XEND=300 m, YEND=0 m, DIAMETER=330.2 mm
 PIPE ROUGHNESS=0.05 mm, LABEL="Pipe-14", WALL=MadeUpW, NSEGMENT=3, LSEGMENT=(100, 100, \\
        100) m, XEND=600 m, \\
        YEND=0 m, DIAMETER=330.2 mm
 PIPE ROUGHNESS=0.05 mm, LABEL="RISER BASE", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(50, 50) m, \\
        XEND=700 m, YEND=0 m, DIAMETER=330.2 mm
 PIPE ROUGHNESS=0.05 mm, LABEL=RISER, WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(20, \\
        20) m, XEND=700 m, YEND=40 m, DIAMETER=254 mm
ENDNETWORKCOMPONENT
"""

_WELL = """\
NETWORKCOMPONENT TYPE=FLOWPATH, TAG=FLOWPATH_2
 PARAMETERS LABEL="Well-1"
 BRANCH FLUID="FLUID-X"
 GEOMETRY LABEL="GEOMETRY-2", XSTART=700 m, YSTART=40 m
 INITIALCONDITIONS INTEMPERATURE=15 C, OUTTEMPERATURE=50 C, PRESSURE=80 bara
 HEATTRANSFER LABEL="To Rock", PIPE=("Pipe-1", "Pipe-14"), HOUTEROPTION=WATER, TAMBIENT=4 C
 RESERVOIRCONTACT LABEL="Res-1", TIME=0 s, PRODIPR=Ipr, INJIPR=Ipr, \\
        PIPE="Pipe-14", SECTION=1, PRESSURE=35 bara, TEMPERATURE=75 C
 PIPE ROUGHNESS=0.05 mm, LABEL="Pipe-1", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(50, \\
        50) m, XEND=800 m, YEND=40 m, DIAMETER=200 mm
 PIPE ROUGHNESS=0.05 mm, LABEL="Pipe-14", WALL=MadeUpW, NSEGMENT=2, LSEGMENT=(50, 50) m, \\
        XEND=800 m, YEND=-60 m, DIAMETER=200 mm
ENDNETWORKCOMPONENT
"""

_NODES = """\
NETWORKCOMPONENT TYPE=JUNCTIONNODE, TAG=JUNCTIONNODE_1
 PARAMETERS LABEL=MadeUpJn
ENDNETWORKCOMPONENT
NETWORKCOMPONENT TYPE=NODE, TAG=NODE_1
 PARAMETERS LABEL="Onshore End", TYPE=CLOSED
ENDNETWORKCOMPONENT
NETWORKCOMPONENT TYPE=NODE, TAG=NODE_2
 PARAMETERS LABEL="Well Bottom", TYPE=CLOSED
ENDNETWORKCOMPONENT
CONNECTION TERMINALS = (NODE_1 FLOWTERM_1, FLOWPATH_1 INLET)
CONNECTION TERMINALS = (FLOWPATH_1 OUTLET, \\
        JUNCTIONNODE_1 MIXTERM)
CONNECTION TERMINALS = (FLOWPATH_2 INLET, JUNCTIONNODE_1 FLOWTERM_1)
CONNECTION TERMINALS = (FLOWPATH_2 OUTLET, NODE_2 FLOWTERM_1)
ENDCASE
"""


def olga_text(
    *,
    end_time: str = "1 d",
    files: str = "PVTFILE=./fluid.tab",
    compositional: str = "OFF",
    title: str = "Synthetic line and well",
    replace: dict[str, str] | None = None,
) -> str:
    """The case with CRLF line ends; each `replace` key must occur, so a fixture cannot rot."""
    text = _HEAD.format(end_time=end_time, files=files, compositional=compositional, title=title)
    text += _LINE + _WELL + _NODES
    for old, new in (replace or {}).items():
        assert old in text, old
        text = text.replace(old, new)
    return text.replace("\n", "\r\n")


def feed_text(**options: object) -> str:
    """A compositional case: FILES names a feed file and no fluid table."""
    return olga_text(files="FEEDFILE=./fluid.mfl", compositional="ON", end_time="24 h", **options)  # type: ignore[arg-type]


# One case per layout trait; every test that must hold for "any OLGA-written case" runs over these.
VARIANTS: dict[str, bytes] = {
    "table_days": olga_text().encode("utf-8"),
    "feed_hours": feed_text().encode("utf-8"),
    "minutes": olga_text(end_time="90 min").encode("utf-8"),
    "inline_comments": olga_text(replace={
        "XEND=300 m, YEND=0 m, DIAMETER=330.2 mm": "XEND=300 m, YEND=0 m, DIAMETER=330.2 mm ! was DIAMETER=999 mm",
    }).encode("utf-8"),
    "cp949": olga_text(title="해저 배관").encode("cp949"),
    "utf8_bom": b"\xef\xbb\xbf" + olga_text(title="해저 배관").encode("utf-8"),
    "lf": olga_text().replace("\r\n", "\n").encode("utf-8"),
}
