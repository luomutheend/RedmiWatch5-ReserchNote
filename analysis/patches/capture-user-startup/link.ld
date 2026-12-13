/* Original Thumb call targets; bit zero marks Thumb state. */
ENTRY(capture_startup)
property_get = 0x6116ef35;
parse_integer = 0x60601c99;
run_command = 0x608d0b0d;
SECTIONS {
  . = 0x6090256c;
  .text : { KEEP(*(.text.capture_startup)) }
  /DISCARD/ : { *(.ARM.attributes) *(.comment) }
}
ASSERT(SIZEOF(.text) == 80, "Replacement must fit the original 80-byte routine")
