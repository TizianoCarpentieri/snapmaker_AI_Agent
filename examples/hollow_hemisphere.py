"""Parametric test piece. Print the rim down twice and inspect the crown before joining."""
import sys

from build123d import Align, Sphere, export_stl

DIAMETER_MM = 80.0
WALL_MM = 1.6
RADIUS = DIAMETER_MM / 2
if not 0 < WALL_MM < RADIUS:
    raise ValueError("Choose a positive wall thinner than the radius.")

# The equator stays at Z=0, including the inner sphere, so the bottom is an annulus.
outer = Sphere(RADIUS, arc_size1=0, arc_size2=90, align=(Align.CENTER, Align.CENTER, Align.MIN))
inner = Sphere(RADIUS - WALL_MM)
export_stl(outer - inner, sys.argv[1], tolerance=0.025, angular_tolerance=0.08)
