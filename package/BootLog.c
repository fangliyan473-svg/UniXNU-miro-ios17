// SPDX-License-Identifier: BSD-2-Clause-Patent
// miroboard bring-up: no UFS log writer yet.
//
// The sheng device package ships a 141 KB BootLog.c that opens an area in the UFS log
// region, keeps a bounded ring of boot events and hands the panic screen a flush hook.
// The source storage builder only links this translation unit; until miroboard grows its
// own writer these stubs keep the archive linkable and the log state observably empty.
#include <stdint.h>

volatile uint32_t boot_log_state;
volatile uint32_t boot_log_rounds;
volatile uint32_t boot_log_errors;
const char *volatile boot_log_open_refusal;

void boot_log_tick(unsigned now)
{
    (void) now;
}
