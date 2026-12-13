/* Offline research candidate for o65m 3.110.078; not a flashable image.
 * Replaces exactly [0x6090256c, 0x609025bc), including four literal words.
 * Keeps persistent/cached mode unchanged. Accepts USER and USER_DEBUG only.
 * A zero shell status means dispatch accepted, not capture-service readiness.
 */
.syntax unified
.cpu cortex-m33
.thumb
.section .text.capture_startup,"ax",%progbits
.global capture_startup
.type capture_startup,%function
.thumb_func
capture_startup:
    push {r4, lr}
    sub sp, #8
    movs r2, #0
    mov r1, sp
    ldr r0, mode_property
    str r2, [sp]
    str r2, [sp, #4]
    bl property_get
    cmp r0, #0
    blt done
    mov r0, sp
    bl parse_integer
    uxtb r0, r0
    ldr r3, cached_mode
    strb r0, [r3]
    cmp r0, #1
    bhi done
    ldr r4, started_flag
    ldrb r3, [r4]
    cmp r3, #0
    bne done
    ldr r0, capture_command
    bl run_command
    cmp r0, #0
    bne done
    movs r0, #1
    strb r0, [r4]
done:
    add sp, #8
    pop {r4, pc}
.balign 4
mode_property:  .word 0x61225b00
cached_mode:    .word 0x61b80701
started_flag:   .word 0x61b80700
capture_command:.word 0x61225b14
.size capture_startup, .-capture_startup
