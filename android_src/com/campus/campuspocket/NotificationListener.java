package com.campus.campuspocket;

import android.app.Notification;
import android.content.Intent;
import android.os.Bundle;
import android.service.notification.NotificationListenerService;
import android.service.notification.StatusBarNotification;
import android.util.Log;

/**
 * 通知监听服务：监听通知栏里支付宝/微信的支付通知，
 * 把标题、正文、包名、通知 id 通过广播发给 Python 层去解析记账。
 *
 * 需要在 AndroidManifest.xml 里声明本服务并申请 BIND_NOTIFICATION_LISTENER_SERVICE
 * 权限（见 android_manifest_application.xml），且用户要手动到系统设置里
 * 给本 App 打开「通知使用权」才会生效——这是安卓的隐私要求，无法绕过。
 */
public class NotificationListener extends NotificationListenerService {

    public static final String TAG = "CampusPocketNLS";
    // 广播 action，Python 端要用同一个字符串注册接收器
    public static final String ACTION = "com.campus.campuspocket.NOTIFICATION";

    @Override
    public void onNotificationPosted(StatusBarNotification sbn) {
        super.onNotificationPosted(sbn);
        try {
            Notification notification = sbn.getNotification();
            if (notification == null) {
                return;
            }
            Bundle extras = notification.extras;
            if (extras == null) {
                return;
            }
            // 只取标题和正文，避免把整条 StatusBarNotification 当 Parcelable
            // 广播出去（不同安卓版本反序列化容易出错）。
            String title = String.valueOf(extras.getCharSequence(Notification.EXTRA_TITLE, ""));
            String text = String.valueOf(extras.getCharSequence(Notification.EXTRA_TEXT, ""));
            String pkg = sbn.getPackageName();
            int nid = sbn.getId();  // 通知 id，Python 端用它去重，防止同一条通知记多次

            Intent intent = new Intent(ACTION);
            intent.putExtra("pkg", pkg);
            intent.putExtra("title", title);
            intent.putExtra("text", text);
            intent.putExtra("nid", nid);
            intent.setPackage(getPackageName());  // 只发给自己 App，提高安全性
            sendBroadcast(intent);
            Log.d(TAG, "broadcast: " + pkg + " | " + title + " | " + text);
        } catch (Exception e) {
            Log.e(TAG, "broadcast failed", e);
        }
    }

    @Override
    public void onNotificationRemoved(StatusBarNotification sbn) {
        super.onNotificationRemoved(sbn);
    }
}
