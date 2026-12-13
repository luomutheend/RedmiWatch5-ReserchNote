set +e

echo "boot mode enter"
set cause `resetcause`
if [ "x$cause" == "xcpu_soft_reset(bootloader)" ]
then
    bootflag write fastboot_ex_flag 1
    if [ $? -eq 1 ]
    then
        echo "write fastboot ex flag fail"
    fi
    echo "will start fastboot & ymodem"
    fastbootd &
    rb -k 32 -f /dev --skip_prefix vela_ --skip_suffix .bin
else
    if [ -e /data/fastboot ]
    then
      echo "will start fastboot & ymodem"
      fastbootd 2000 &
      set pid $!
      rb -k 32 -f /dev --skip_prefix vela_ --skip_suffix .bin -r 3 -i 1
      wait $pid
    fi
fi
