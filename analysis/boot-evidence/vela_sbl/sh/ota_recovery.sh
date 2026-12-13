#!/bin/sh
set +e

echo " "
echo "check -e /data/ota/ota.zip"
if [ ! -e /data/ota/ota.zip ]
then
    echo "ota.zip not exist"
    echo " "
    echo "normal boot ..."
    exit
fi

echo " "
echo "ota.zip exist"
echo "ota boot ..."

echo " "
echo "check battery"
set updatable `xr_battery_man check`
if [ $updatable -ne 1 ]
then
    echo "Low Battery, abort ota"
    echo " "
    echo "normal boot ..."
    #exit
else
	echo "Battery level check ok"
fi

echo -e -n "0" >> /data/sbl_ota_sh_times
set ota_run_times `cat /data/sbl_ota_sh_times`
set ota_sh_times_max "0000"
if [ $ota_run_times == $ota_sh_times_max ]
then
    echo " "
    echo "sbl try ota many times !"
    echo "abort ota"
    echo "delete ota.zip"
    rm -r /data/ota_tmp
    rm /data/ota/ota.zip
    rm /data/update_times
    rm /data/sbl_ota_sh_times
    rm /data/finish_ota_sh
    echo " "
    echo "normal boot ..."
    exit
fi

echo " "
echo "mount /data/ota/ota.zip to /ota"
mount -t zipfs -o /data/ota/ota.zip /ota

echo " "
echo "load vela_ota.bin"
time "xr_load_image -n /ota/vela_ota.bin"
if [ $? -ne 0 ]
then
    echo "load vela_ota.bin failed"
    echo " "
    echo "normal boot ..."
    exit
else
    echo "load vela_ota.bin ok"
fi

echo " "
echo "verify vela_ota.bin"
time "xr_avb_verify ota/vela_ota.bin etc/ssl/curl/key.avb"
if [ $? -ne 0 ]
then
    echo "verify vela_ota.bin failed"
    echo " "
    echo "normal boot ..."
    exit
else
    echo "verify vela_ota.bin ok"
fi

echo " "
echo "will boot ota ..."
boot /ota/vela_ota.bin
