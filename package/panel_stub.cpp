// Stubs that let the legacy display presenter be qualified on a board whose
// peripheral map is not the OnePlus 13T's (PaganiPeripherals.h is PKX110).
//
// NativeLegacyDisplay needs pagani_panel_set_power(); Stage7Probe additionally
// references pagani_input_allocate/pagani_panel_allocate and the two static
// initializers of the excluded translation units. The allocators return null so
// the probe takes its "no peripherals" path instead of touching GENI/SPMI.

extern "C" void pagani_panel_set_power(unsigned) { }

extern "C" void *pagani_input_allocate() { return 0; }
extern "C" void *pagani_panel_allocate() { return 0; }

extern "C" void miro_pagani_init_noop() { }

// The excluded objects used to provide these; alias them to the no-op so the
// linker resolves Stage7Probe's references without pulling the drivers in.
asm(".globl __GLOBAL__sub_I_PaganiInput.cpp\n"
    "\t.set __GLOBAL__sub_I_PaganiInput.cpp, _miro_pagani_init_noop");
asm(".globl __GLOBAL__sub_I_PaganiPanel.cpp\n"
    "\t.set __GLOBAL__sub_I_PaganiPanel.cpp, _miro_pagani_init_noop");
