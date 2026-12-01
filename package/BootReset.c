// SPDX-License-Identifier: MIT
// miroboard bring-up: no board reset glue yet.
//
// sheng's BootReset.c drives the SM8550 SPMI arbiter, the PSCI feature probe and the
// Gunyah watchdog for its "restart into fastboot" boot argument. miroboard hands reboot
// to the vendor firmware, so only a placeholder is needed for the source storage link.
void miro_board_reset_placeholder(void)
{
}
