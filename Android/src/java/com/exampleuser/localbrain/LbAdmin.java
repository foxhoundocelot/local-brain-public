package com.exampleuser.localbrain;

import android.app.admin.DeviceAdminReceiver;

// 2.7.25: lets a status panel be made "device owner" from the Dell (adb shell dpm set-device-owner ...), so hub updates install
// without anyone pressing Install. It asks for no admin powers of its own (empty policy list). Settings > Silent updates turns it off.
public class LbAdmin extends DeviceAdminReceiver {
}
