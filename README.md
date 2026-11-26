# Maya 2024 熊形剪影平面建模

將熊身的 SVG 封閉輪廓建成可編輯的平面四邊形網格。建議先開啟 [654 面整理版](sample/bear_topology_clean_2024.ma)，在 Maya 按 `2` 對照控制網格與平滑剪影，按 `3` 查看平滑效果。

![整理版線框。綠線為原內圈，金線為沿剪影的環線，橘點為轉角。](sample/bear_topology_clean_preview.png)

## 場景版本

| 場景 | 四邊面數 | 相較初版減少 | 佈線差異 |
| --- | ---: | ---: | --- |
| [初版](sample/bear_topology_2024.ma) · [線框](sample/bear_topology_preview.png) | 1,664 | — | 按輪廓弧長分配頂點，在耳根及腳掌交界等 10 處轉角加支撐邊。 |
| [減面版](sample/bear_topology_reduced_2024.ma) · [線框](sample/bear_topology_reduced_preview.png) | 612 | 63.2% | 保留外框與第一圈頂點，減少中央網格密度。 |
| [整理版](sample/bear_topology_clean_2024.ma) · [線框](sample/bear_topology_clean_preview.png) | 654 | 60.7% | 增加 42 面，把耳朵、側身與腳掌的收線往內移，形成可連續選取的第二圈。 |

## 在 Maya 裡修改

場景使用公分，熊身寬 20 cm，位於 XY 平面。一般外框邊長約 3.9–5.9 mm，尖角兩側刻意加密。第一圈向內偏移約 1.06 mm。可用 Outliner 裡的選取集選取對應元件。

| 選取集 | 用途 |
| --- | --- |
| `bear_inner_loop` | 150 條邊的第一圈，對應預覽綠線。 |
| `bear_contour_flow_loop` | 整理版的第二圈，共 150 條邊，對應預覽金線。 |
| `bear_corner_vertices` | 10 個保形角點，對應預覽橘點。 |
| `bear_support_vertices` | 各角點兩側的 20 個支撐頂點，用來調整轉角的圓銳程度。 |

## 重建範例

輸入是 [bear.svg](sample/bear.svg)。檔案同時含有點陣圖和一條封閉的熊身路徑，腳本讀取向量路徑。在 Windows 使用 Maya 2024 的 `mayapy.exe`、NumPy 和 PySide2。以下 PowerShell 指令從儲存庫根目錄執行，會在系統暫存目錄建立新的輸出資料夾。

```powershell
$mayaRoot = (Get-ItemProperty 'HKLM:/SOFTWARE/Autodesk/Maya/2024/Setup/InstallPath').MAYA_INSTALL_LOCATION
$mayapy = Join-Path $mayaRoot 'bin/mayapy.exe'
$output = (New-Item -ItemType Directory -Path (Join-Path ([IO.Path]::GetTempPath()) ("bear-topology-" + [guid]::NewGuid().ToString("N")))).FullName
Copy-Item -LiteralPath './sample/bear.svg' -Destination $output
foreach ($script in @('sample_mesh.py', 'reduce_sample.py', 'clean_sample.py')) {
    & $mayapy (Join-Path './scripts' $script) $output
    if ($LASTEXITCODE -ne 0) { throw "建模腳本執行失敗：$script" }
}
Get-ChildItem -LiteralPath $output
```

第一支腳本建立初版；其餘兩支各自讀取初版，產生減面版與整理版以及對應的線框 PNG。這組腳本針對此熊身輪廓：路徑解析、取樣數、角點判定及中央網格配置都依此樣本設定。替換成其他 SVG 時需重新配置和驗證。

## 驗證結果

已在 Maya 2024 獨立模式下儲存並重新開啟場景。整理版的外輪廓與第一圈各 150 個頂點，座標及 UV 均與初版逐點相同。兩條環線皆通過 Maya edge loop 選取檢查。對初版與整理版各細分兩次後，600 個邊界取樣點的最大位置差為 0 cm。
