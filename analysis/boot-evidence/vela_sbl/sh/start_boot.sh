#!/bin/sh

set +e

set boot_from_flag "user"
set cal_flag "no_cal"
set factory_cal "user_nocal"

bootflag read resetcause_flag
if [ $? -eq 0 ]
then
    echo "boot from flag is factory"
    set boot_from_flag "factory"
fi

bootflag read calibration_flag
if [ $? -eq 1 ]
then
    echo "calibration flag is true"
    set cal_flag "cal"
fi

if [ $boot_from_flag == "factory" ]
then
    if [ $cal_flag == "cal" ]
    then
        set factory_cal "factory_cal"
    fi
fi

if [ $boot_from_flag == "factory" ]
then
    if [ $cal_flag == "no_cal" ]
    then
        set factory_cal "factory_nocal"
    fi
fi

if [ $factory_cal == "factory_cal" ]
then
    echo "factory read calibration true,set cal mode"
    xr_set_bootmode -m CAL_MODE
fi

if [ $factory_cal == "factory_nocal" ]
then
    xr_shake_hands
    if [ $? -eq 1 ]
    then
        echo "handshake return and set cal mode"
        xr_set_bootmode -m CAL_MODE
    fi
fi

echo "start logo display"
xr_display_img 0

echo "buttons check"
fbl_erasure buttons_check
echo "force_dl_flag check"
if [ -e /ppt/force_dl_flag ]
then
	rm /ppt/force_dl_flag
	fbl_erasure flag_check
fi

echo "buttons check"
fbl_erasure buttons_check

xr_sbl_dump

xr_efusetest -m

xr_index_update

if [ $boot_from_flag == "factory" ]
then
    xr_load_image -n tee_f
    xr_load_image -n ap_f
    xr_avb_verify /dev/tee_f etc/ssl/curl/key.avb
    if [ $? -eq 0 ]
    then
        echo "avb_verify tee_f success!"
    else
        echo "avb_verify tee_f fail!"
    fi
    xr_avb_verify /dev/ap_f etc/ssl/curl/key.avb
    if [ $? -eq 0 ]
    then
        echo "avb_verify ap_f success!"
    else
        echo "avb_verify ap_f fail!"
    fi
    boot /dev/tee_f
fi

if [ $boot_from_flag == "user" ]
then
    xr_load_image -n tee
    xr_load_image -n ap
    xr_avb_verify /dev/tee etc/ssl/curl/key.avb
    if [ $? -eq 0 ]
    then
        echo "avb_verify tee success!"
    else
        echo "avb_verify tee fail!"
    fi
    xr_avb_verify /dev/ap etc/ssl/curl/key.avb
    if [ $? -eq 0 ]
    then
        echo "avb_verify ap success!"
    else
        echo "avb_verify ap fail!"
    fi
    boot /dev/tee
fi
