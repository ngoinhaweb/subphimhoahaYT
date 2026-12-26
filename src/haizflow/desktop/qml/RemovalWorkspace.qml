import QtQuick
import QtQuick.Controls.Basic
import QtQuick.Layouts
import "."

Item {
    id: root
    focus: true
    property var lama: AppController.lamaRemoval
    property int tab: 0
    property string sourcePath: ""
    property string outputPath: ""
    property var regions: []
    property int selected: -1
    property bool processed: false
    property real split: 0.5
    property bool protect: true
    property real seconds: 0
    property var audioPaths: []
    property string pendingStage: ""
    readonly property var modes: ["sub", "logo", "watermark"]
    readonly property var currentBox: selected >= 0 && selected < regions.length ? regions[selected].box : [0,0,0,0]
    signal packagesRequested()
    property var savedRegions: [[], [], []]
    property var savedSeconds: [0, 0, 0]

    function setTab(i) {
        if (lama.busy || tab === i) return
        let saved = savedRegions.slice(), times = savedSeconds.slice()
        if (tab < 3) { saved[tab] = regions.slice(); times[tab] = seconds }
        savedRegions = saved; savedSeconds = times
        tab = i; regions = i < 3 ? savedRegions[i].slice() : []
        seconds = i < 3 ? savedSeconds[i] : 0
        selected = regions.length ? 0 : -1; processed = false
        lama.clearSuggestions()
        pendingStage = i > 0 && i < 3 && !!sourcePath ? "preview" : ""
        if (i < 3 && sourcePath) refresh(false)
    }
    function addRegion(box) {
        let next = regions.slice()
        next.push({box: box, start: 0, end: lama.duration, track: false})
        regions = next; selected = next.length - 1
    }
    function updateRegion(patch) {
        if (selected < 0 || selected >= regions.length) return
        let next = regions.slice()
        next[selected] = Object.assign({}, next[selected], patch)
        regions = next
    }
    function removeRegion() {
        let next = regions.slice()
        if (selected < 0) return
        next.splice(selected, 1); regions = next
        selected = Math.min(selected, next.length - 1)
    }
    function refresh(result) {
        if (!sourcePath || tab >= 3 || lama.busy) return
        processed = result
        lama.preview(sourcePath, seconds, modes[tab], regions, tab === 2 && protect, result)
    }
    function acceptVideo(path) {
        if (lama.busy || !path || !lama.loadSource(path)) return
        sourcePath = path; seconds = 0; outputPath = lama.defaultOutput(path)
        regions = []; selected = -1; processed = false; lama.clearSuggestions()
        savedRegions = [[], [], []]; savedSeconds = [0, 0, 0]
        pendingStage = tab > 0 && tab < 3 ? "preview" : ""
        refresh(false)
    }
    function searchRegions() {
        if (!sourcePath || lama.busy || tab < 1 || tab > 2) return
        pendingStage = "search"
        lama.suggest(sourcePath, tab === 2 ? "watermark" : "logo")
    }
    Connections {
        target: root.lama
        function onChanged() {
            if (root.pendingStage && !root.lama.busy) deferredSearch.restart()
        }
    }
    Timer {
        id: deferredSearch
        interval: 100
        onTriggered: {
            if (root.lama.busy) return
            const stage = root.pendingStage
            root.pendingStage = ""
            if (root.tab < 1 || root.tab > 2) return
            if (stage === "preview") {
                if (root.lama.message === "Đã cập nhật xem trước.") root.searchRegions()
                return
            }
            if (stage !== "search") return
            const boxes = root.lama.suggestions
            if (boxes.length) {
                for (let i=0; i<boxes.length; ++i) {
                    const b = boxes[i]
                    const duplicate = root.regions.some(r => r.box.every((v,k) => Math.abs(v-b[k]) < 0.5))
                    if (!duplicate) root.addRegion(b)
                }
                root.lama.clearSuggestions()
            }
        }
    }
    function acceptDrop(drop) {
        if (!drop.urls || lama.busy) return
        let paths = []
        for (let i = 0; i < drop.urls.length; ++i) {
            const p = lama.localPath(String(drop.urls[i]))
            if (p.toLowerCase().endsWith(".mp4")) paths.push(p)
        }
        if (!paths.length) return
        if (tab === 3) { audioPaths = paths; lama.extractAudio(paths) }
        else acceptVideo(paths[0])
    }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: UiMetrics.pageMargin
        spacing: Theme.space12

        PageHeader {
            Layout.fillWidth: true
            title: qsTr("Xóa sub")
            subtitle: qsTr("Xóa phụ đề, logo và watermark bằng AI cục bộ")
            StudioButton {
                text: qsTr("Gói tài nguyên")
                enabled: !lama.busy
                onClicked: root.packagesRequested()
            }
        }
    AppTabBar {
        Layout.fillWidth: true
        currentIndex: root.tab
        tabs: [qsTr("Xóa sub Hoa Hạ"), qsTr("Xóa logo"), qsTr("Xóa watermark"), qsTr("Trích xuất MP3")]
        onActivated: function(index) { root.setTab(index) }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: root.tab !== 3
        StudioField {
            Layout.fillWidth: true
            text: root.sourcePath
            readOnly: true
            placeholderText: qsTr("Kéo thả MP4 hoặc chọn video")
        }
        StudioButton {
            text: qsTr("Chọn video")
            enabled: !lama.busy
            onClicked: { const p = lama.chooseInput(); if (p) root.acceptVideo(p) }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.preferredHeight: 34
        visible: root.tab !== 3
        color: Theme.surfaceMuted
        Text { anchors.centerIn: parent; text: qsTr("Thả video vào đây"); color: Theme.textMuted }
        DropArea { anchors.fill: parent; onDropped: function(drop) { root.acceptDrop(drop) } }
    }
    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab !== 3
        spacing: Theme.space12
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
            Rectangle {
                id: stage
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 180
                color: "#101010"
                clip: true
                Image {
                    id: frameImage
                    anchors.fill: parent
                    source: lama.originalUrl
                    fillMode: Image.PreserveAspectFit
                    cache: false
                    asynchronous: true
                }
                Item {
                    x: stage.width * root.split
                    width: stage.width * (1 - root.split)
                    height: stage.height
                    clip: true
                    visible: root.processed && !!lama.previewUrl
                    Image {
                        x: -stage.width * root.split
                        width: stage.width; height: stage.height
                        source: lama.previewUrl
                        fillMode: Image.PreserveAspectFit
                        cache: false
                    }
                }
                Item {
                    x: stage.width * root.split
                    height: stage.height
                    width: 2
                    visible: root.processed && !!lama.previewUrl
                    Rectangle { anchors.fill: parent; color: "white" }
                    Rectangle {
                        anchors.centerIn: parent
                        width: 32; height: 32; radius: 16
                        color: "white"
                        Text { anchors.centerIn: parent; text: "‹ ›"; color: "#202020"; font.bold: true }
                    }
                    MouseArea {
                        x: -16; width: 34; height: parent.height
                        cursorShape: Qt.SizeHorCursor
                        onPositionChanged: function(mouse) {
                            if (!pressed) return
                            const point = mapToItem(stage, mouse.x, mouse.y)
                            root.split = Math.max(0, Math.min(1, point.x / stage.width))
                        }
                    }
                }
                Text {
                    anchors.centerIn: parent
                    visible: frameImage.status !== Image.Ready
                    text: qsTr("Chọn video để xem trước")
                    color: Theme.textMuted
                }
                Item {
                    anchors.centerIn: parent
                    width: frameImage.paintedWidth
                    height: frameImage.paintedHeight
                    visible: root.tab === 0 && !root.processed && frameImage.status === Image.Ready
                    Repeater {
                        model: lama.detectedBoxes
                        Rectangle {
                            required property var modelData
                            x: parent.width * modelData[0] / 100
                            y: parent.height * modelData[1] / 100
                            width: parent.width * modelData[2] / 100
                            height: parent.height * modelData[3] / 100
                            color: "#22e8a75d"
                            border.color: "#ffbd72"
                            border.width: 2
                        }
                    }
                }
                Text {
                    anchors.left: parent.left
                    anchors.top: parent.top
                    anchors.margins: 10
                    visible: root.processed && !!lama.previewUrl
                    text: qsTr("Nguồn") + "  ·  " + qsTr("Kéo vạch để so sánh")
                    color: "white"
                    style: Text.Outline
                    styleColor: "black"
                }
                Item {
                    id: canvas
                    x: (stage.width - frameImage.paintedWidth) / 2
                    y: (stage.height - frameImage.paintedHeight) / 2
                    width: frameImage.paintedWidth
                    height: frameImage.paintedHeight
                    visible: root.tab > 0 && !root.processed && frameImage.status === Image.Ready
                    MouseArea {
                        id: drawArea
                        anchors.fill: parent
                        enabled: !lama.busy
                        property point origin
                        property point endpoint
                        property bool drawing: false
                        onPressed: function(mouse) {
                            origin = Qt.point(mouse.x, mouse.y)
                            endpoint = origin
                            drawing = true
                        }
                        onPositionChanged: function(mouse) {
                            if (drawing) endpoint = Qt.point(
                                Math.max(0, Math.min(width, mouse.x)),
                                Math.max(0, Math.min(height, mouse.y)))
                        }
                        onReleased: {
                            if (drawing && width > 0 && height > 0) {
                                const x = Math.min(origin.x, endpoint.x)
                                const y = Math.min(origin.y, endpoint.y)
                                const w = Math.abs(endpoint.x - origin.x)
                                const h = Math.abs(endpoint.y - origin.y)
                                if (w >= 5 && h >= 5)
                                    root.addRegion([100*x/width, 100*y/height, 100*w/width, 100*h/height])
                            }
                            drawing = false
                        }
                        onCanceled: drawing = false
                    }
                    Rectangle {
                        visible: drawArea.drawing
                        x: Math.min(drawArea.origin.x, drawArea.endpoint.x)
                        y: Math.min(drawArea.origin.y, drawArea.endpoint.y)
                        width: Math.abs(drawArea.endpoint.x - drawArea.origin.x)
                        height: Math.abs(drawArea.endpoint.y - drawArea.origin.y)
                        color: "#33e8a75d"
                        border.color: "#ffbd72"
                        border.width: 2
                    }
                    Repeater {
                        model: root.regions
                        Rectangle {
                            required property int index
                            required property var modelData
                            property var draft: null
                            readonly property var shownBox: draft || modelData.box
                            x: canvas.width * shownBox[0] / 100
                            y: canvas.height * shownBox[1] / 100
                            width: canvas.width * shownBox[2] / 100
                            height: canvas.height * shownBox[3] / 100
                            color: "#33e8a75d"
                            border.color: index === root.selected ? "#ffbd72" : "#81d4c1"
                            border.width: 2
                            MouseArea {
                                anchors.fill: parent
                                enabled: !lama.busy
                                property point origin
                                property var initial
                                onPressed: function(mouse) {
                                    root.selected = index
                                    initial = modelData.box.slice()
                                    origin = mapToItem(canvas, mouse.x, mouse.y)
                                }
                                onPositionChanged: function(mouse) {
                                    if (!pressed || !initial) return
                                    const p = mapToItem(canvas, mouse.x, mouse.y)
                                    const x = Math.max(0, Math.min(100-initial[2], initial[0]+100*(p.x-origin.x)/canvas.width))
                                    const y = Math.max(0, Math.min(100-initial[3], initial[1]+100*(p.y-origin.y)/canvas.height))
                                    parent.draft = [x,y,initial[2],initial[3]]
                                }
                                onReleased: { const b=parent.draft; if(b) root.updateRegion({box:b}); parent.draft=null }
                                onCanceled: parent.draft=null
                            }
                            Rectangle {
                                width: 12; height: 12
                                anchors.right: parent.right; anchors.bottom: parent.bottom
                                color: "#ffbd72"
                                visible: index === root.selected
                                MouseArea {
                                    anchors.fill: parent
                                    enabled: !lama.busy
                                    property var initial
                                    property point origin
                                    onPressed: function(mouse) {
                                        initial = modelData.box.slice()
                                        origin = mapToItem(canvas, mouse.x, mouse.y)
                                    }
                                    onPositionChanged: function(mouse) {
                                        if (!pressed || !initial) return
                                        const p = mapToItem(canvas, mouse.x, mouse.y)
                                        const w = Math.max(1, Math.min(100-initial[0], initial[2]+100*(p.x-origin.x)/canvas.width))
                                        const h = Math.max(1, Math.min(100-initial[1], initial[3]+100*(p.y-origin.y)/canvas.height))
                                        parent.parent.draft = [initial[0],initial[1],w,h]
                                    }
                                    onReleased: { const b=parent.parent.draft; if(b) root.updateRegion({box:b}); parent.parent.draft=null }
                                    onCanceled: parent.parent.draft=null
                                }
                            }
                        }
                    }
                }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { text: root.seconds.toFixed(1) + " s"; color: Theme.textMuted }
                Slider {
                    Layout.fillWidth: true
                    from: 0; to: Math.max(0.01, lama.duration - 0.05)
                    value: root.seconds
                    enabled: !!root.sourcePath && !lama.busy
                    onMoved: root.seconds = value
                    onPressedChanged: if (!pressed && root.sourcePath && !lama.busy) root.refresh(false)
                }
            }
            Slider {
                Layout.fillWidth: true
                visible: root.processed
                from: 0; to: 1
                value: root.split
                onMoved: root.split = value
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(110, Math.max(28, root.regions.length * 19 + 8))
                visible: root.tab > 0 && root.regions.length > 0
                color: Theme.surfaceMuted
                clip: true
                Repeater {
                    model: root.regions
                    Rectangle {
                        required property int index
                        required property var modelData
                        x: parent.width * Number(modelData.start) / Math.max(0.01, lama.duration)
                        y: 4 + index * 19
                        width: Math.max(3, parent.width * (Number(modelData.end) - Number(modelData.start)) / Math.max(0.01, lama.duration))
                        height: 15
                        radius: 3
                        color: root.selected === index ? "#e8a75d" : "#537d76"
                        MouseArea {
                            anchors.fill: parent
                            onClicked: { root.selected = index }
                        }
                    }
                }
            }
            RowLayout {
                StudioButton { text: qsTr("Nguồn"); enabled: !lama.busy && !!root.sourcePath; onClicked: root.refresh(false) }
                StudioButton { text: qsTr("So sánh kết quả"); enabled: !lama.busy && !!root.sourcePath; onClicked: root.refresh(true) }
                Item { Layout.fillWidth: true }
            }
        }
        Flickable {
            Layout.preferredWidth: 320
            Layout.fillHeight: true
            contentWidth: width
            contentHeight: controls.implicitHeight
            clip: true
            boundsBehavior: Flickable.StopAtBounds
            ColumnLayout {
                id: controls
                width: parent.width
                spacing: Theme.space8
            Text {
                Layout.fillWidth: true
                text: root.tab === 0 ? qsTr("Tự nhận diện phụ đề trong hình và tái tạo nền bằng LaMa.") : qsTr("Vùng gợi ý được thêm tự động. Hãy kiểm tra trước khi xóa.")
                color: Theme.textMuted; wrapMode: Text.WordWrap
            }
            RowLayout {
                visible: root.tab > 0
                StudioButton {
                    text: qsTr("Tìm vùng")
                    enabled: !!root.sourcePath && !lama.busy
                    onClicked: root.searchRegions()
                }
                StudioButton { text: qsTr("Thêm"); enabled: !lama.busy; onClicked: root.addRegion([30,30,20,12]) }
                StudioButton { text: qsTr("Xóa"); enabled: root.selected >= 0 && !lama.busy; onClicked: root.removeRegion() }
            }
            StudioComboBox {
                Layout.fillWidth: true
                visible: root.tab > 0 && lama.suggestions.length > 0
                model: lama.suggestions.map((v,i) => qsTr("Thêm gợi ý ") + (i+1))
                currentIndex: -1
                onActivated: index => root.addRegion(lama.suggestions[index])
            }
            Text {
                visible: root.tab > 0
                text: qsTr("Danh sách vùng") + " · " + root.regions.length
                color: Theme.text
                font.weight: Font.DemiBold
            }
            Repeater {
                model: root.tab > 0 ? root.regions : []
                StudioButton {
                    required property int index
                    required property var modelData
                    Layout.fillWidth: true
                    text: qsTr("Vùng ") + (index+1) + "  ·  " + Number(modelData.start).toFixed(1)
                        + " – " + Number(modelData.end).toFixed(1) + " s"
                    variant: root.selected === index ? "primary" : "secondary"
                    enabled: !lama.busy
                    onClicked: root.selected = index
                }
            }
            RowLayout {
                visible: root.tab > 0 && root.selected >= 0
                Repeater {
                    model: ["X", "Y", qsTr("Rộng"), qsTr("Cao")]
                    ColumnLayout {
                        required property int index
                        required property string modelData
                        Layout.fillWidth: true
                        Text { text: modelData; color: Theme.textMuted }
                        StudioField {
                            Layout.fillWidth: true
                            text: String(Math.round(root.currentBox[index]*10)/10)
                            enabled: !lama.busy
                            onEditingFinished: {
                                let b = root.currentBox.slice()
                                b[index] = Number(text.replace(",", "."))
                                if (b[0]>=0 && b[1]>=0 && b[2]>0 && b[3]>0 && b[0]+b[2]<=100 && b[1]+b[3]<=100)
                                    root.updateRegion({box:b})
                            }
                        }
                    }
                }
            }
            RowLayout {
                visible: root.tab > 0 && root.selected >= 0
                Text { text: qsTr("Từ (s)"); color: Theme.textMuted }
                StudioField {
                    Layout.fillWidth: true
                    text: root.selected >= 0 ? String(root.regions[root.selected].start) : "0"
                    onEditingFinished: { const v=Number(text); if(v>=0 && root.selected>=0) root.updateRegion({start:v}) }
                }
                Text { text: qsTr("Đến (s)"); color: Theme.textMuted }
                StudioField {
                    Layout.fillWidth: true
                    text: root.selected >= 0 ? String(root.regions[root.selected].end) : "0"
                    onEditingFinished: { const v=Number(text); if(v>0 && root.selected>=0) root.updateRegion({end:v}) }
                }
            }
            StudioCheckBox {
                visible: root.tab > 0 && root.selected >= 0
                text: qsTr("Theo dõi vùng di chuyển")
                checked: root.selected >= 0 && root.regions[root.selected].track
                onToggled: root.updateRegion({track:checked})
            }
            StudioCheckBox {
                visible: root.tab === 2
                text: qsTr("Bảo vệ phụ đề gốc")
                checked: root.protect
                onToggled: root.protect = checked
            }
            RowLayout {
                visible: root.tab > 0
                StudioButton { text: qsTr("Lưu mẫu"); enabled: root.regions.length > 0 && !lama.busy; onClicked: lama.saveRegions(root.regions) }
                StudioButton {
                    text: qsTr("Mở mẫu"); enabled: !lama.busy
                    onClicked: { const v=lama.loadRegions(); if(v.length) { root.regions=v; root.selected=0 } }
                }
            }
            }
        }
    }
    RowLayout {
        Layout.fillWidth: true
        visible: root.tab !== 3
        StudioField { Layout.fillWidth: true; text: root.outputPath; readOnly: true; placeholderText: qsTr("Video đầu ra") }
        StudioButton {
            text: qsTr("Lưu tại")
            enabled: !!root.sourcePath && !lama.busy
            onClicked: { const p=lama.chooseOutput(root.sourcePath); if(p) root.outputPath=p }
        }
    }
    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab === 3
        color: Theme.surfaceMuted
        border.color: Theme.outlineStrong
        ColumnLayout {
            anchors.centerIn: parent
            Text { text: qsTr("Thả một hoặc nhiều video MP4 để tự lưu MP3 cùng thư mục"); color: Theme.text }
            StudioButton {
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Chọn video")
                enabled: !lama.busy
                onClicked: { const paths=lama.chooseVideos(); if(paths.length) { root.audioPaths=paths; lama.extractAudio(paths) } }
            }
            StudioButton {
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Mở thư mục kết quả")
                enabled: lama.audioOutputs.length > 0 && !lama.busy
                onClicked: lama.openAudioFolder()
            }
            Text { text: lama.audioOutputs.join("\n"); color: Theme.textMuted; wrapMode: Text.Wrap }
        }
        DropArea { anchors.fill: parent; onDropped: function(drop) { root.acceptDrop(drop) } }
    }
    Text {
        Layout.fillWidth: true
        text: lama.message || qsTr("Chọn video để bắt đầu.")
        color: Theme.textMuted
        wrapMode: Text.WordWrap
    }
    ProgressBar { Layout.fillWidth: true; from: 0; to: 100; value: lama.percent; visible: lama.busy && lama.activity === "render" }
    RowLayout {
        Layout.fillWidth: true
        StudioButton {
            text: lama.paused ? qsTr("Tiếp tục") : qsTr("Tạm dừng")
            visible: lama.busy && lama.activity === "render"
            onClicked: lama.togglePause()
        }
        StudioButton {
            text: qsTr("Hủy xử lý")
            visible: lama.busy && lama.activity === "render"
            enabled: lama.busy
            onClicked: lama.cancel()
        }
        Item { Layout.fillWidth: true }
        StudioButton {
            text: qsTr("Bắt đầu xóa")
            variant: "primary"
            visible: root.tab !== 3
            enabled: !!root.sourcePath && !!root.outputPath && !lama.busy && (root.tab === 0 || root.regions.length > 0)
            onClicked: lama.startProtected(root.sourcePath, root.outputPath, root.modes[root.tab], root.regions, root.tab === 2 && root.protect)
        }
    }
    }
}
