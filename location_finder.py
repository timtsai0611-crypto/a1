import os.path
import json

from qgis.PyQt.QtCore import QSettings, QTranslator, QCoreApplication, QTimer, QUrl
from qgis.PyQt.QtGui import QIcon, QColor
from qgis.PyQt.QtWidgets import QAction
from qgis.PyQt.QtNetwork import QNetworkRequest

from qgis.core import (
    QgsProject,
    QgsPointXY,
    QgsCoordinateReferenceSystem,
    QgsCoordinateTransform,
    QgsNetworkAccessManager
)
from qgis.gui import QgsVertexMarker

# 載入圖示資源與介面
from .resources import *
from .my_first_plugin_dialog import MyFirstPluginDialog


class MyFirstPlugin:
    """QGIS Plugin Implementation."""

    def __init__(self, iface):
        """建構子：初始化介面、定時器與地圖紅點標記"""
        self.iface = iface
        self.plugin_dir = os.path.dirname(__file__)

        # 初始化多國語言設定
        locale = QSettings().value('locale/userLocale')[0:2]
        locale_path = os.path.join(
            self.plugin_dir,
            'i18n',
            'MyFirstPlugin_{}.qm'.format(locale))

        if os.path.exists(locale_path):
            self.translator = QTranslator()
            self.translator.load(locale_path)
            QCoreApplication.installTranslator(self.translator)

        self.actions = []
        self.menu = self.tr(u'&My First Plugin')
        self.first_start = None

        # === 以下為即時追蹤功能初始化 ===
        # 1. 設定你的 Cloudflare Worker API 網址
        self.api_url = "https://workers.dev"

        # 2. 建立地圖上的動態紅點標記
        self.marker = QgsVertexMarker(self.iface.mapCanvas())
        self.marker.setColor(QColor(255, 0, 0))             # 紅色
        self.marker.setIconSize(16)                         # 圖示大小
        self.marker.setIconType(QgsVertexMarker.ICON_CIRCLE)# 圓形標記
        self.marker.setPenWidth(3)
        self.marker.hide()                                  # 預設先隱藏，啟動追蹤才顯示

        # 3. 建立定時器，每 3000 毫秒 (3秒) 自動向 Cloudflare 抓取最新坐標
        self.timer = QTimer()
        self.timer.timeout.connect(self.fetch_latest_location)

    def tr(self, message):
        return QCoreApplication.translate('MyFirstPlugin', message)

    def add_action(
        self,
        icon_path,
        text,
        callback,
        enabled_flag=True,
        add_to_menu=True,
        add_to_toolbar=True,
        status_tip=None,
        whats_this=None,
        parent=None):

        icon = QIcon(icon_path)
        action = QAction(icon, text, parent)
        action.triggered.connect(callback)
        action.setEnabled(enabled_flag)

        if status_tip is not None:
            action.setStatusTip(status_tip)

        if whats_this is not None:
            action.setWhatsThis(whats_this)

        if add_to_toolbar:
            self.iface.addToolBarIcon(action)

        if add_to_menu:
            self.iface.addPluginToMenu(self.menu, action)

        self.actions.append(action)
        return action

    def initGui(self):
        """建立 QGIS 工具列圖示與選單項目"""
        icon_path = ':/plugins/my_first_plugin/icon.png'
        self.add_action(
            icon_path,
            text=self.tr(u'開始 / 停止即時定位'),
            callback=self.run,
            parent=self.iface.mainWindow())
        self.first_start = True

    def unload(self):
        """關閉或移除外掛時清理定時器與地圖標記"""
        if self.timer.isActive():
            self.timer.stop()
        if self.marker:
            self.iface.mapCanvas().scene().removeItem(self.marker)

        for action in self.actions:
            self.iface.removePluginMenu(self.tr(u'&My First Plugin'), action)
            self.iface.removeToolBarIcon(action)

    def fetch_latest_location(self):
        """向 Cloudflare Worker 發送非同步請求"""
        request = QNetworkRequest(QUrl(self.api_url))
        reply = QgsNetworkAccessManager.instance().get(request)
        reply.finished.connect(lambda: self.on_location_received(reply))

    def on_location_received(self, reply):
        """收到 Cloudflare 回傳的 JSON 後更新地圖紅點位置"""
        if reply.error():
            self.iface.messageBar().pushMessage(
                "Cloudflare 連線錯誤", reply.errorString(), level=2, duration=3
            )
            reply.deleteLater()
            return

        try:
            # 解析回傳的 JSON 格式: {"lon": 121.4627, "lat": 25.0112}
            raw_data = bytes(reply.readAll()).decode('utf-8')
            data = json.loads(raw_data)
            lon = float(data["lon"])
            lat = float(data["lat"])

            # 坐標轉換：WGS84 (EPSG:4326) -> 目前地圖畫布的坐標系 (如 EPSG:3857)
            src_crs = QgsCoordinateReferenceSystem("EPSG:4326")
            dest_crs = self.iface.mapCanvas().mapSettings().destinationCrs()
            transform = QgsCoordinateTransform(src_crs, dest_crs, QgsProject.instance())
            map_point = transform.transform(QgsPointXY(lon, lat))

            # 顯示並更新紅點位置
            self.marker.setCenter(map_point)
            self.marker.show()

            # 讓地圖畫面中心跟著紅點移動
            self.iface.mapCanvas().setCenter(map_point)
            self.iface.mapCanvas().refresh()

        except Exception as e:
            self.iface.messageBar().pushMessage(
                "資料解析失敗", str(e), level=2, duration=3
            )
        finally:
            reply.deleteLater()

    def run(self):
        """點擊綠色插頭圖示時：切換開始/停止即時追蹤"""
        if self.timer.isActive():
            self.timer.stop()
            self.marker.hide()
            self.iface.mapCanvas().refresh()
            self.iface.messageBar().pushMessage(
                "即時定位", "已停止自動更新", level=0, duration=3
            )
        else:
            self.fetch_latest_location()  # 立刻抓取第一次坐標
            self.timer.start(3000)        # 每 3000 毫秒 (3秒) 自動更新一次
            self.iface.messageBar().pushMessage(
                "即時定位", "開始每 3 秒從 Cloudflare 更新位置...", level=0, duration=3
            )
