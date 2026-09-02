// Smoke-test solid: 20 mm cube, 2 mm walls, printable on U1 defaults.
// Units: millimetres.

outer = 20;
wall  = 2;

difference() {
    cube(outer, center = true);
    cube(outer - 2 * wall, center = true);
}
