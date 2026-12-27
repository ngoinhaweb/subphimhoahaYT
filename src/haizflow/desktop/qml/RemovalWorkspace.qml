import QtMultimedia
import QtQuick.Dialogs as Dialogs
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

    readonly property var titles: ["Xóa sub Hoa Hạ", "Xóa logo", "Xóa Watermark", "Trích xuất MP3"]
    property bool playback: false
    property int focusPane: 0
    property int panelWidth: 330
    function stopVideos() {
        original.stop(); cleaned.stop()
        original.source = ""; cleaned.source = ""
        playback = false; focusPane = 0
    }
    onVisibleChanged: if (!visible && playback) { original.pause(); cleaned.pause() }
    MediaPlayer {
        id: original
        videoOutput: leftVideo
        audioOutput: AudioOutput { muted: true }
        onPositionChanged: if (root.playback && !seek.pressed) root.seconds = position / 1000
        onMediaStatusChanged: if (mediaStatus === MediaPlayer.EndOfMedia) cleaned.stop()
    }
    MediaPlayer { id: cleaned; videoOutput: rightVideo; audioOutput: AudioOutput {} }
    Timer {
        interval: 350; repeat: true; running: original.playing
        onTriggered: if (Math.abs(original.position - cleaned.position) > 120) cleaned.position = original.position
    }
    Connections {
        target: root.lama
        function onRenderComplete(a,b) {
            root.seconds = 0; root.processed = true; root.playback = true
            original.source = a; cleaned.source = b
        }
    }
    property bool protect: true
    property real seconds: 0
    property var audioPaths: []
    property string pendingStage: ""
    property string subtitleMode: "gaussian"
    readonly property bool blurSelected: subtitleMode !== "lama"
    property int gaussianStrength: 170
    property int gaussianOpacity: 20
    property color gaussianColor: "#000000"
    readonly property var gaussianColors: ["#000000", "#FFFFFF", "#808080", "#FF0000", "#00FF00", "#0000FF", "#FFFF00"]
    Dialogs.ColorDialog {
        id: gaussianPicker
        title: qsTr("Chọn màu nền")
        selectedColor: root.gaussianColor
        onAccepted: { root.gaussianColor = selectedColor; root.stopVideos(); root.refresh(true) }
    }
    property bool showLamaMask: false
    readonly property var modes: [subtitleMode === "gaussian" ? "sub-gaussian:" + gaussianStrength + ":" + gaussianOpacity + ":" + String(gaussianColor) : subtitleMode === "blur" ? "sub-blur" : "sub", "logo", "watermark"]
    readonly property var currentBox: selected >= 0 && selected < regions.length ? regions[selected].box : [0,0,0,0]
    signal packagesRequested()
    property var savedRegions: [[], [], []]
    property var savedSeconds: [0, 0, 0]

    property var workspaces: [{}, {}, {}, {}]
    property bool subtitleTracking: true
    function setTab(i) {
        if (lama.busy || tab === i) return
        if (playback) seconds = original.position / 1000
        let states = workspaces.slice()
        states[tab] = {source:sourcePath, output:outputPath, regions:regions.slice(),
                       seconds:seconds, selected:selected, protect:protect, tracking:subtitleTracking,
                       audio:audioPaths.slice()}
        workspaces = states
        stopVideos()
        let state = states[i]
        tab = i
        sourcePath = state.source || ""; outputPath = state.output || ""
        regions = (state.regions || []).slice(); seconds = state.seconds || 0
        selected = state.selected === undefined ? -1 : state.selected
        protect = state.protect === undefined ? true : state.protect
        subtitleTracking = state.tracking === undefined ? true : state.tracking
        audioPaths = state.audio || []
        processed = false; pendingStage = ""
        lama.clearSuggestions()
        if (i < 3 && sourcePath && lama.loadSource(sourcePath)) refresh(false)
    }
    function addRegion(box) {
        let next = regions.slice()
        next.push({box: box, start: 0, end: lama.duration, track: tab === 0 ? subtitleTracking : false})
        regions = next; selected = next.length - 1
    }
    function addDrawnRegion(box) {
        if (tab === 0 && !blurSelected) {
            const dx = 400 / lama.frameWidth
            const dy = 400 / lama.frameHeight
            const left = Math.max(0, box[0] - dx)
            const top = Math.max(0, box[1] - dy)
            const right = Math.min(100, box[0] + box[2] + dx)
            const bottom = Math.min(100, box[1] + box[3] + dy)
            addRegion([left, top, right-left, bottom-top])
        } else addRegion(box)
    }
    function updateRegion(patch) {
        if (selected < 0 || selected >= regions.length) return
        let next = regions.slice()
        next[selected] = Object.assign({}, next[selected], patch)
        if (root.subtitleMode === "gaussian" && patch.box) {
            next[selected].automatic = false
            next[selected].padded = false
        }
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
        lama.preview(sourcePath, seconds, modes[tab], regions, tab > 0 && protect, result)
    }
    function acceptVideo(path) {
        if (lama.busy || !path || !lama.loadSource(path)) return
        stopVideos()
        sourcePath = path; seconds = 0; outputPath = lama.defaultOutput(path)
        regions = []; selected = -1; processed = false; pendingStage = ""
        lama.clearSuggestions()
        refresh(false)
    }
    function searchRegions() {
        if (!sourcePath || lama.busy || tab > 2) return
        if (tab === 0) {
            regions = []; selected = -1
            pendingStage = "sub"
            refresh(false)
        } else {
            pendingStage = "search"
            lama.suggest(sourcePath, tab === 2 ? "watermark" : "logo")
        }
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
            if (stage === "sub" && root.tab === 0) {
                if (root.lama.detectedBoxes.length) {
                    root.regions = []
                    if (root.subtitleMode === "gaussian") {
                        let bands = root.lama.detectedBoxes.map(box => ({
                            box: box, start: 0, end: lama.duration, track: true,
                            automatic: true, padded: true
                        }))
                        root.regions = bands; root.selected = 0
                    } else root.addRegion(root.lama.detectedBoxes[0])
                }
                return
            }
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
    DropArea { anchors.fill: parent; onDropped: function(drop) { root.acceptDrop(drop) } }
    ColumnLayout {
        anchors.fill: parent
        anchors.margins: UiMetrics.pageMargin
        spacing: Theme.space12

        PageHeader {
            Layout.fillWidth: true
            title: root.titles[root.tab]
            subtitle: root.tab === 3 ? "Âm thanh được lưu cạnh video gốc" : qsTr("Xóa phụ đề, logo và watermark bằng AI cục bộ")
            StudioButton {
                text: qsTr("Gói tài nguyên")
                enabled: !lama.busy
                onClicked: root.packagesRequested()
            }
        }
    RowLayout {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab !== 3
        spacing: Theme.space12
        ColumnLayout {
            Layout.fillWidth: true
            Layout.fillHeight: true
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

            RowLayout {
                Layout.fillWidth: true
                Layout.fillHeight: true
                spacing: 8
            Rectangle {
                id: stage
                Layout.fillWidth: true
                Layout.fillHeight: true
                Layout.minimumHeight: 180
                color: "#101010"
                clip: true
                Image {
                    id: frameImage
                    visible: !root.playback
                    anchors.fill: parent
                    source: lama.originalUrl
                    fillMode: Image.PreserveAspectFit
                    cache: false
                    asynchronous: true
                }
                Image {
                    anchors.fill: parent
                    source: lama.maskUrl
                    fillMode: Image.PreserveAspectFit
                    cache: false
                    visible: root.showLamaMask && root.processed && !root.playback && !!lama.maskUrl
                }

                visible: root.focusPane !== 2
                Layout.preferredWidth: 1
                DropArea { anchors.fill: parent; onDropped: function(drop) { root.acceptDrop(drop) } }
                VideoOutput { id: leftVideo; anchors.fill: parent; visible: root.playback }
                Text {
                    anchors.centerIn: parent
                    visible: !root.playback && frameImage.status !== Image.Ready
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
                            border.color: "#63adff"
                            Label { y: -22; text: "Phụ đề"; color: "#83c2ff"; background: Rectangle {color: "#bf111111"} }
                            border.width: 2
                        }
                    }
                }
                Label { x: 10; y: 10; text: "Nguồn"; color: "white"; padding: 6; background: Rectangle { color: "#bb101010"; radius: 4 } }
                Item {
                    id: canvas
                    x: (stage.width - frameImage.paintedWidth) / 2
                    y: (stage.height - frameImage.paintedHeight) / 2
                    width: frameImage.paintedWidth
                    height: frameImage.paintedHeight
                    visible: !root.processed && frameImage.status === Image.Ready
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
                                    root.addDrawnRegion([100*x/width, 100*y/height, 100*w/width, 100*h/height])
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
                        radius: 4
                        border.color: "#63adff"
                        border.width: 2
                    }
                    Repeater {
                        model: root.regions
                        Rectangle {
                            id: regionRect
                            required property int index
                            required property var modelData
                            property var draft: null
                            visible: !(root.tab === 0 && !root.blurSelected && modelData.track && root.seconds > 0)
                            readonly property var shownBox: draft || modelData.box
                            x: canvas.width * shownBox[0] / 100
                            y: canvas.height * shownBox[1] / 100
                            width: canvas.width * shownBox[2] / 100
                            height: canvas.height * shownBox[3] / 100
                            radius: 4
                            color: root.tab === 1 ? "#2554daba" : "#25ed728b"
                            Label {
                                y: parent.y > 24 ? -23 : 0
                                text: root.tab === 0 ? "Phụ đề" : (root.tab === 1 ? "Logo " : "Watermark ") + (index+1)
                                color: "white"; padding: 3
                                background: Rectangle { radius: 3; color: "#bf111111" }
                            }
                            border.color: index === root.selected ? "#ffbd72" : (root.tab === 1 ? "#81d4c1" : "#ef7895")
                            border.width: root.tab === 0 ? 0 : 2
                            Canvas {
                                anchors.fill: parent
                                visible: root.tab === 0
                                onWidthChanged: requestPaint()
                                onHeightChanged: requestPaint()
                                onPaint: {
                                    const ctx = getContext("2d")
                                    ctx.clearRect(0,0,width,height)
                                    ctx.strokeStyle = "#63adff"; ctx.lineWidth = 2
                                    ctx.setLineDash([5,4])
                                    ctx.strokeRect(1,1,width-2,height-2)
                                }
                            }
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
                            Repeater {
                                model: root.tab === 0 ? [[0,0],[.5,0],[1,0],[0,.5],[1,.5],[0,1],[.5,1],[1,1]] : [[1,1]]
                                Rectangle {
                                    required property var modelData
                                    readonly property real hx: modelData[0]
                                    readonly property real hy: modelData[1]
                                    width: 14; height: 14
                                    x: regionRect.width * hx - width/2
                                    y: regionRect.height * hy - height/2
                                    radius: 3; color: "#ffbd72"
                                    visible: regionRect.index === root.selected
                                    Text {
                                        anchors.centerIn: parent
                                        text: hx === .5 ? "↕" : hy === .5 ? "↔" : (hx === hy ? "⤡" : "⤢")
                                        color: "#202020"; font.pixelSize: 12
                                    }
                                    MouseArea {
                                        anchors.fill: parent
                                        enabled: !lama.busy
                                        property var initial
                                        property point origin
                                        onPressed: function(m) {
                                            initial = regionRect.modelData.box.slice()
                                            origin = mapToItem(canvas,m.x,m.y)
                                        }
                                        onPositionChanged: function(m) {
                                            if (!pressed || !initial) return
                                            const p = mapToItem(canvas,m.x,m.y)
                                            const dx = 100*(p.x-origin.x)/canvas.width
                                            const dy = 100*(p.y-origin.y)/canvas.height
                                            let l=initial[0], t=initial[1], r=l+initial[2], b=t+initial[3]
                                            if (hx === 0) l=Math.max(0,Math.min(r-1,l+dx))
                                            if (hx === 1) r=Math.min(100,Math.max(l+1,r+dx))
                                            if (hy === 0) t=Math.max(0,Math.min(b-1,t+dy))
                                            if (hy === 1) b=Math.min(100,Math.max(t+1,b+dy))
                                            regionRect.draft=[l,t,r-l,b-t]
                                        }
                                        onReleased: {
                                            if (regionRect.draft) root.updateRegion({box:regionRect.draft})
                                            regionRect.draft=null
                                        }
                                        onCanceled: regionRect.draft=null
                                    }
                                }
                            }
                        }
                    }
                }
            }

            Rectangle {
                Layout.fillWidth: true; Layout.fillHeight: true; Layout.preferredWidth: 1
                color: "#101010"; clip: true
                visible: root.processed && root.focusPane !== 1
                Image { anchors.fill: parent; source: lama.previewUrl; visible: !root.playback; fillMode: Image.PreserveAspectFit; cache: false }
                VideoOutput { id: rightVideo; anchors.fill: parent; visible: root.playback }
                Label { x: 10; y: 10; text: "Kết quả"; color: "white"; padding: 6; background: Rectangle { color: "#bb101010"; radius: 4 } }
            }
            }
            RowLayout {
                Layout.fillWidth: true
                Text { text: root.seconds.toFixed(1) + " s"; color: Theme.textMuted }
                Slider {
                    id: seek
                    Layout.fillWidth: true
                    from: 0; to: Math.max(0.01, lama.duration - 0.05)
                    value: root.seconds
                    enabled: !!root.sourcePath && !lama.busy
                    onMoved: root.seconds = value

                    onPressedChanged: if (!pressed && root.sourcePath && !lama.busy) {
                        if (root.playback) { original.position = value*1000; cleaned.position = value*1000 }
                        else root.refresh(root.processed)
                    }
                }
            }
            Rectangle {
                Layout.fillWidth: true
                Layout.preferredHeight: Math.min(110, Math.max(28, root.regions.length * 19 + 8))
                visible: root.regions.length > 0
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

                StudioButton {
                    visible: root.playback
                    text: original.playing ? "Dừng" : "Phát"
                    onClicked: {
                        if (original.playing) { original.pause(); cleaned.pause() }
                        else { cleaned.position = original.position; original.play(); cleaned.play() }
                    }
                }
                StudioButton { text: "Nguồn"; enabled: !lama.busy && !!root.sourcePath; onClicked: root.focusPane = root.processed ? 1 : 0 }
                StudioButton { text: "Kết quả"; visible: root.processed; onClicked: root.focusPane = 2 }
                StudioButton { text: "So sánh"; enabled: !lama.busy && !!root.sourcePath; onClicked: { root.focusPane = 0; if (!root.playback) root.refresh(true) } }
                StudioCheckBox {
                    visible: root.tab === 0 && !root.blurSelected && root.processed && !!lama.maskUrl
                    text: qsTr("Hiện mặt nạ LaMa")
                    checked: root.showLamaMask
                    onToggled: root.showLamaMask = checked
                }
                StudioButton { text: "Chỉnh vùng"; visible: root.processed; enabled: !lama.busy; onClicked: { root.stopVideos(); root.refresh(false) } }
                Item { Layout.fillWidth: true }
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

        }
        Rectangle {
            Layout.preferredWidth: 5; Layout.fillHeight: true; color: handle.containsMouse ? "#e8a75d" : Theme.surfaceMuted
            MouseArea {
                id: handle; anchors.fill: parent; hoverEnabled: true; cursorShape: Qt.SplitHCursor
                property real startX
                onPressed: function(m) { startX = m.x }
                onPositionChanged: function(m) { if (pressed) root.panelWidth = Math.max(275, Math.min(500,root.panelWidth + startX - m.x)) }
            }
        }
        Flickable {
            Layout.preferredWidth: Math.min(root.panelWidth,root.width*0.4)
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
                visible: root.tab === 0
                text: qsTr("Cách xử lý"); color: Theme.text
            }
            RowLayout {
                visible: root.tab === 0
                StudioButton {
                    text: qsTr("Bằng Gaussian Blur")
                    variant: root.subtitleMode === "gaussian" ? "primary" : "secondary"
                    enabled: !lama.busy
                    onClicked: { root.subtitleMode = "gaussian"; root.stopVideos(); root.refresh(false) }
                }
                StudioButton {
                    text: qsTr("Làm mờ")
                    variant: root.subtitleMode === "blur" ? "primary" : "secondary"
                    enabled: !lama.busy
                    onClicked: { root.subtitleMode = "blur"; root.stopVideos(); root.refresh(false) }
                }
                StudioButton {
                    text: qsTr("Bằng LaMa")
                    variant: !root.blurSelected ? "primary" : "secondary"
                    enabled: !lama.busy
                    onClicked: { root.subtitleMode = "lama"; root.stopVideos(); root.refresh(false) }
                }
            }
            Text {
                Layout.fillWidth: true
                text: root.tab === 0 ? (root.subtitleMode === "gaussian" ? qsTr("Che phụ đề gốc bằng dải nền làm mờ ngang. Giữ màu sắc và chuyển động của hình ảnh phía sau.") : root.blurSelected ? qsTr("Tự nhận diện và làm mờ phụ đề theo khung hình.") : qsTr("Tự nhận diện phụ đề trong hình và tái tạo nền bằng LaMa.")) : qsTr("Vùng gợi ý được thêm tự động. Hãy kiểm tra trước khi xóa.")
                color: Theme.textMuted; wrapMode: Text.WordWrap
            }
            ColumnLayout {
                visible: root.tab === 0 && root.subtitleMode === "gaussian"
                Layout.fillWidth: true
                Text { text: qsTr("Độ mờ") + " · " + root.gaussianStrength + "%"; color: Theme.text }
                Slider {
                    Layout.fillWidth: true
                    from: 0; to: 200; stepSize: 1
                    value: root.gaussianStrength
                    enabled: !lama.busy
                    onMoved: root.gaussianStrength = Math.round(value)
                }
                Text { text: qsTr("Màu nền") + " · " + root.gaussianOpacity + "%"; color: Theme.text }
                RowLayout {
                    Repeater {
                        model: root.gaussianColors
                        Rectangle {
                            required property string modelData
                            width: 26; height: 26; radius: 4; color: modelData
                            border.width: root.gaussianColor.toString().toUpperCase() === modelData ? 3 : 1
                            border.color: Theme.outlineStrong
                            MouseArea { anchors.fill: parent; enabled: !lama.busy; onClicked: root.gaussianColor = modelData }
                        }
                    }
                    StudioButton { text: "+"; enabled: !lama.busy; onClicked: gaussianPicker.open() }
                }
                Slider {
                    Layout.fillWidth: true
                    from: 0; to: 100; stepSize: 1; value: root.gaussianOpacity
                    enabled: !lama.busy
                    onMoved: root.gaussianOpacity = Math.round(value)
                }
                StudioButton {
                    text: qsTr("Xem trước kết quả")
                    enabled: !!root.sourcePath && !lama.busy
                    onClicked: root.refresh(true)
                }
            }
            RowLayout {
                visible: root.tab < 3
                StudioButton {
                    text: root.tab === 0 ? qsTr("Tìm vùng sub") : qsTr("Tìm vùng")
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
                visible: root.tab < 3
                text: qsTr("Danh sách vùng") + " · " + root.regions.length
                color: Theme.text
                font.weight: Font.DemiBold
            }
            Repeater {
                model: root.regions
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
                visible: root.selected >= 0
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
                visible: root.selected >= 0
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
                visible: root.tab === 0 || (root.tab > 0 && root.tab < 3 && root.selected >= 0)
                text: root.tab === 0 ? qsTr("Theo dõi vùng sub di chuyển") : qsTr("Theo dõi vùng di chuyển")
                checked: root.tab === 0 ? root.subtitleTracking : (root.selected >= 0 && root.regions[root.selected].track)
                enabled: !lama.busy && !!root.sourcePath
                onToggled: {
                    if (root.tab === 0) {
                        root.subtitleTracking = checked
                        if (root.selected >= 0) root.updateRegion({track:checked})
                        else if (!checked) root.searchRegions()
                    } else root.updateRegion({track:checked})
                }
            }
            StudioCheckBox {
                visible: root.tab > 0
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
    Rectangle {
        Layout.fillWidth: true
        Layout.fillHeight: true
        visible: root.tab === 3
        color: Theme.surfaceMuted
        border.color: Theme.outlineStrong

        RowLayout {
            anchors.fill: parent; anchors.margins: 18
            ColumnLayout {
                Layout.fillWidth: true
            Text { text: qsTr("Thả một hoặc nhiều video MP4 để tự lưu MP3 cùng thư mục"); color: Theme.text }
            StudioButton {
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Chọn video")
                enabled: !lama.busy
                onClicked: { const paths=lama.chooseVideos(); if(paths.length) { root.audioPaths=paths; lama.extractAudio(paths) } }
            }

            }
            Rectangle { Layout.fillHeight: true; Layout.preferredWidth: 1; color: Theme.outlineStrong }
            ColumnLayout {
                Layout.preferredWidth: 320
                Text { text: "Tệp MP3 đã lưu"; color: Theme.text; font.bold: true }
                ListView {
                    Layout.fillWidth: true; Layout.fillHeight: true; clip: true
                    model: lama.audioOutputs
                    delegate: Text { width: ListView.view.width; text: modelData; color: Theme.textMuted; wrapMode: Text.WrapAnywhere; padding: 8 }
                }
            StudioButton {
                Layout.alignment: Qt.AlignHCenter
                text: qsTr("Mở thư mục kết quả")
                enabled: lama.audioOutputs.length > 0 && !lama.busy
                onClicked: lama.openAudioFolder()

            }
            }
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
            onClicked: { if (root.playback) root.outputPath = lama.defaultOutput(root.sourcePath); root.stopVideos(); lama.startProtected(root.sourcePath, root.outputPath, root.modes[root.tab], root.regions, root.tab > 0 && root.protect) }
        }
    }
    }
}
