/*
  main.cpp - Main loop for Arduino sketches
  Copyright (c) 2005-2013 Arduino Team.  All right reserved.

  This library is free software; you can redistribute it and/or
  modify it under the terms of the GNU Lesser General Public
  License as published by the Free Software Foundation; either
  version 2.1 of the License, or (at your option) any later version.

  This library is distributed in the hope that it will be useful,
  but WITHOUT ANY WARRANTY; without even the implied warranty of
  MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
  Lesser General Public License for more details.

  You should have received a copy of the GNU Lesser General Public
  License along with this library; if not, write to the Free Software
  Foundation, Inc., 51 Franklin St, Fifth Floor, Boston, MA  02110-1301  USA
*/

#define ARDUINO_MAIN
#include "Arduino.h"

/*
 * Cortex-M3 Systick IT handler
 */
/*
extern void SysTick_Handler( void )
{
  // Increment tick count each ms
  TimeTick_Increment() ;
}
*/

// Weak empty variant initialization function.
// May be redefined by variant files.
void initVariant() __attribute__((weak));
void initVariant() {
#ifdef DAVINCI_10
    // Reclaim heater, stepper, and beeper pins from Arduino init()'s USART/CAN
    // peripheral assignments before delay(1) and setup(), and ensure thermistor
    // analog inputs have pull-ups disabled.
    PIO_Configure(PIOA, PIO_OUTPUT_0, PIO_PA12 | PIO_PA13, PIO_DEFAULT);
    PIO_Configure(PIOA, PIO_OUTPUT_1, PIO_PA0, PIO_DEFAULT);
    PIO_Configure(PIOB, PIO_OUTPUT_0, PIO_PB15, PIO_DEFAULT);
    PIO_Configure(PIOB, PIO_OUTPUT_1, PIO_PB5 | PIO_PB8, PIO_DEFAULT);
    PIO_Configure(PIOB, PIO_INPUT, PIO_PB20 | PIO_PB21, PIO_DEFAULT);
    PIO_Configure(PIOD, PIO_OUTPUT_0, PIO_PD4 | PIO_PD5, PIO_DEFAULT);
    PIO_Configure(PIOD, PIO_OUTPUT_1, PIO_PD6, PIO_DEFAULT);
#endif
}

/*
 * \brief Main entry point of Arduino application
 */
int main(void) {
    // Initialize watchdog
    watchdogSetup();

    init();

    initVariant();

    delay(1);

#if defined(USBCON)
//	USBDevice.attach();
#endif

    setup();

    for (;;) {
        loop();
        if (serialEventRun)
            serialEventRun();
    }

    return 0;
}
