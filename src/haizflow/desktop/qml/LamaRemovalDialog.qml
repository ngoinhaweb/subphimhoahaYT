import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

AppDialog {
    id: root
    title: qsTr("Xóa sub")
    subtitle: qsTr("Tái tạo nền video bằng LaMa cục bộ")
    preferredWidth: 650
    maximumHeight: 700
    dismissible: !AppController.lamaRemoval.busy
    property var lama: AppController.lamaRemoval
    property string sourcePath: ""
    property string outputPath: ""
    property int mode: 0

    RowLayout {
        Layout.fillWidth: true
        StudioComboBox {
            Layout.fillWidth: true
            model: [qsTr("Xóa sub tự động"), qsTr("Xóa watermark"), qsTr("Xóa logo")]
            onCurrentIndexChanged: root.mode = currentIndex
        }
        StudioButton {
            text: qsTr("Gói tài nguyên")
            enabled: !root.lama.busy
            onClicked: root.packagesRequested()
        }
    }
    FormSection {
        Layout.fillWidth: true
        title: qsTr("Video nguồn")
        RowLayout {
            Layout.fillWidth: true
            StudioField {
                Layout.fillWidth: true
                text: root.sourcePath
                readOnly: true
                placeholderText: qsTr("Chọn video")
            }
            StudioButton {
                text: qsTr("Chọn tệp")
                enabled: !root.lama.busy
                onClicked: {
                    const p = root.lama.chooseInput()
                    if (p) { root.sourcePath = p; root.outputPath = ""; root.lama.clearSuggestions() }
                }
            }
        }
    }
    FormSection {
        Layout.fillWidth: true
        visible: root.mode !== 0
        title: qsTr("Vùng cố định cần xóa · % khung hình")
        RowLayout {
            Layout.fillWidth: true
            StudioButton {
                text: qsTr("Tự tìm vùng lớp phủ")
                enabled: !!root.sourcePath && !root.lama.busy
                onClicked: root.lama.suggest(root.sourcePath, root.mode === 1 ? "watermark" : "logo")
            }
            StudioComboBox {
                Layout.fillWidth: true
                visible: root.lama.suggestions.length > 0
                model: root.lama.suggestions.map((box, i) => qsTr("Vùng gợi ý ") + (i + 1))
                currentIndex: -1
                enabled: !root.lama.busy
                onActivated: index => {
                    const box = root.lama.suggestions[index]
                    for (let i = 0; i < 4; ++i) regionFields.itemAt(i).fieldText = String(box[i])
                }
            }
        }
        RowLayout {
            Layout.fillWidth: true
            Repeater {
                id: regionFields
                model: ["X", "Y", qsTr("Rộng"), qsTr("Cao")]
                ColumnLayout {
                    required property int index
                    required property string modelData
                    Layout.fillWidth: true
                    Text { text: modelData; color: Theme.textMuted }
                    StudioField {
                        id: valueField
                        Layout.fillWidth: true
                        text: ["70", "3", "25", "14"][index]
                        enabled: !root.lama.busy
                        property real numericValue: Number(text.replace(",", "."))
                    }
                    property real value: valueField.numericValue
                    property alias fieldText: valueField.text
                }
            }
        }
        Text {
            text: qsTr("Nhập tọa độ vùng logo hoặc watermark cần xóa. Vùng này áp dụng xuyên suốt video.")
            color: Theme.textMuted
            wrapMode: Text.WordWrap
            Layout.fillWidth: true
        }
    }
    FormSection {
        Layout.fillWidth: true
        title: qsTr("Video đầu ra")
        RowLayout {
            Layout.fillWidth: true
            StudioField {
                Layout.fillWidth: true
                text: root.outputPath
                readOnly: true
                placeholderText: qsTr("Chọn tệp MP4 mới")
            }
            StudioButton {
                text: qsTr("Lưu tại")
                enabled: !!root.sourcePath && !root.lama.busy
                onClicked: {
                    const p = root.lama.chooseOutput(root.sourcePath)
                    if (p) root.outputPath = p
                }
            }
        }
    }
    Text {
        Layout.fillWidth: true
        text: root.lama.message || qsTr("Chọn video và cài LaMa trong Gói tài nguyên trước khi xử lý.")
        color: Theme.textMuted
        wrapMode: Text.WordWrap
    }
    ProgressBar { Layout.fillWidth: true; from: 0; to: 100; value: root.lama.percent; visible: root.lama.busy }
    footerActions: [
        StudioButton {
            text: root.lama.paused ? qsTr("Tiếp tục") : qsTr("Tạm dừng")
            visible: root.lama.busy && !root.lama.suggesting
            onClicked: root.lama.togglePause()
        },
        StudioButton {
            text: root.lama.suggesting ? qsTr("Đang tìm…") : root.lama.busy ? qsTr("Hủy xử lý") : qsTr("Đóng")
            enabled: !root.lama.suggesting
            variant: "ghost"
            onClicked: root.lama.busy ? root.lama.cancel() : root.close()
        },
        StudioButton {
            text: qsTr("Bắt đầu xóa")
            variant: "primary"
            enabled: !!root.sourcePath && !!root.outputPath && !root.lama.busy
            onClicked: {
                let region = []
                for (let i = 0; i < 4; ++i) region.push(regionFields.itemAt(i).value)
                root.lama.start(root.sourcePath, root.outputPath, ["sub","watermark","logo"][root.mode], region)
            }
        }
    ]
    signal packagesRequested()
}
