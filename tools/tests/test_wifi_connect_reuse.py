"""Production connect transaction must preserve an already authorized link."""

import sys as _a20_sys
from pathlib import Path as _A20Path
_a20_suite_tools = _A20Path(__file__).resolve().parents[1]
_a20_sys.path[:0] = [str(_a20_suite_tools), str(_a20_suite_tools / "fs"), str(_a20_suite_tools.parent.parent / "tools"), str(_a20_suite_tools.parent.parent / "tools/cli")]
from pathlib import Path
import subprocess
import tempfile
import unittest
from tests.tools.tests.test_usb_hid_readiness import function

ROOT = Path(__file__).resolve().parents[3]
MODEL = r'''
#include <stdint.h>
#include <string.h>
#include <assert.h>
#include <errno.h>
#include <unistd.h>
#include <arpa/inet.h>
#include "user/wifi/control.h"
#include "user/wifi/station_network.h"
static struct wifi_link_state current = {.idle = true};
static unsigned scans, joins, leaves, starts, stops, lease;
static void IOLog(const char *format, ...){(void)format;}
static struct wifi_link_state link_state(void){return current;}
static bool stopping(void){return false;}
bool wifi_dhcp_running(struct wifi_network *net){(void)net; return lease;}
bool wifi_lease_address(struct wifi_network *net, char ip[INET_ADDRSTRLEN]){(void)net; (void)ip; return lease;}
void wifi_stop_dhcp(struct wifi_network *net){(void)net; stops++; lease=0;}
static int wifi_start_dhcp(struct wifi_network *net){(void)net; starts++; lease=1; return 0;}
static void leave(void){leaves++; current=(struct wifi_link_state){.idle=true};}
static void publish(void){}
static int scan(const struct wifi_command *cmd){(void)cmd; scans++; return 0;}
static int join(const struct wifi_command *cmd){
 (void)cmd; joins++;
 if(current.connected)return -EBUSY;
 current=(struct wifi_link_state){.connected=true,.authorized=true};return 0;
}
uint64_t wifi_monotonic_ms(void){return 0;}
static const struct wifi_radio_ops ops = {
 .link=link_state, .stopping=stopping, .scan=scan, .join=join, .leave=leave, .publish=publish,
};
static struct wifi_network network = {.radio=&ops, .interface="en3"};
'''
MAIN = r'''
int main(void){
 struct wifi_command cmd={.ssid_length=8};memcpy(cmd.ssid,"WHU-WLAN",8);
 assert(!wifi_connect_network(&network, &cmd));assert(scans==1&&joins==1&&starts==1&&lease);
 unsigned stopped=stops;
 assert(!wifi_connect_network(&network, &cmd));assert(scans==1&&joins==1&&starts==1&&lease&&stops==stopped);
 lease=0;assert(!wifi_connect_network(&network, &cmd));assert(scans==1&&joins==1&&starts==2&&lease);
 /* SSIDs are exact bytes, including embedded NULs. */
 cmd.ssid_length=4;memcpy(cmd.ssid,"a\0bc",4);
 assert(!wifi_connect_network(&network, &cmd));assert(scans==2&&joins==2&&leaves==1);
 assert(!wifi_connect_network(&network, &cmd));assert(scans==2&&joins==2&&leaves==1);
 cmd.ssid[3]='d';assert(!wifi_connect_network(&network, &cmd));assert(scans==3&&joins==3&&leaves==2);
 return 0;
}
'''

class WifiConnectReuse(unittest.TestCase):
    def test_production_connect_preserves_lease_and_retries_dhcp(self):
        code = function((ROOT / 'user/wifi/station_network.c').read_text(), 'wifi_connect_network')
        with tempfile.TemporaryDirectory() as temp:
            source, binary = Path(temp) / 'test.c', Path(temp) / 'test'
            source.write_text(MODEL + code + MAIN)
            subprocess.run(['cc', '-std=gnu11', '-Wall', '-Wextra', '-Werror',
                            '-Wno-unused-function', '-fsanitize=undefined', '-I', str(ROOT),
                            str(source), '-o', str(binary)], check=True, capture_output=True)
            subprocess.run([str(binary)], check=True, capture_output=True)

if __name__ == '__main__':
    unittest.main()
