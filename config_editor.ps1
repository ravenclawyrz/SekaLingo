# SekaLingo 启动配置图形编辑器（双击 配置.bat 打开）
# 解析 config.bat 的 set KEY=VALUE 行并在保存时原样写回（保留注释与顺序）
Add-Type -AssemblyName System.Windows.Forms
Add-Type -AssemblyName System.Drawing

$cfgPath = Join-Path $PSScriptRoot 'config.bat'
if (-not (Test-Path $cfgPath)) {
  [System.Windows.Forms.MessageBox]::Show("config.bat 未找到", "SekaLingo 配置", 'OK', 'Error') | Out-Null
  exit 1
}
$lines = Get-Content $cfgPath -Encoding Default
$values = @{}
foreach ($ln in $lines) {
  if ($ln -match '^\s*set\s+(\w+)=(.*)$') { $values[$Matches[1]] = $Matches[2] }
}
function Get-Val($k) { if ($values.ContainsKey($k)) { $values[$k] } else { '' } }

$f = New-Object System.Windows.Forms.Form
$f.Text = 'SekaLingo 启动配置'
$f.ClientSize = New-Object System.Drawing.Size(560, 400)
$f.StartPosition = 'CenterScreen'
$f.Font = New-Object System.Drawing.Font('Microsoft YaHei UI', 9)

$y = 15
function Add-Label($text, $x, $yy) {
  $l = New-Object System.Windows.Forms.Label
  $l.Text = $text; $l.Location = New-Object System.Drawing.Point($x, $yy); $l.AutoSize = $true
  $f.Controls.Add($l)
}
function Add-Box($key, $x, $yy, $w) {
  $t = New-Object System.Windows.Forms.TextBox
  $t.Location = New-Object System.Drawing.Point($x, $yy)
  $t.Size = New-Object System.Drawing.Size($w, 23)
  $t.Text = Get-Val $key
  $t.Name = $key
  $f.Controls.Add($t)
}

Add-Label '运行方式 MODE（wsl 推荐，无需 Windows Python）：' 20 $y
$mode = New-Object System.Windows.Forms.ComboBox
$mode.Location = New-Object System.Drawing.Point(330, $y - 3)
$mode.Size = New-Object System.Drawing.Size(190, 23)
$mode.DropDownStyle = 'DropDownList'
$mode.Items.AddRange(@('wsl', 'win')) | Out-Null
$mode.SelectedIndex = if ((Get-Val 'MODE') -eq 'win') { 1 } else { 0 }
$mode.Name = 'MODE'
$f.Controls.Add($mode)

$y += 42
Add-Label 'WSL 发行版（留空用默认）：' 20 $y
Add-Box 'WSL_DISTRO' 330 $y 190
$y += 34
Add-Label '项目在 WSL 内的路径（留空自动检测）：' 20 $y
Add-Box 'WSL_PROJECT_DIR' 330 $y 190
$y += 34
Add-Label 'Windows Python 路径（win 模式，留空自动探测）：' 20 $y
Add-Box 'WIN_PYTHON' 330 $y 190
$y += 34
Add-Label '服务地址 HOST（局域网访问改为 0.0.0.0）：' 20 $y
Add-Box 'HOST' 330 $y 190
$y += 34
Add-Label '端口 PORT：' 20 $y
Add-Box 'PORT' 330 $y 190

$y += 50
$btn = New-Object System.Windows.Forms.Button
$btn.Text = '保存并关闭'
$btn.Location = New-Object System.Drawing.Point(330, $y)
$btn.Size = New-Object System.Drawing.Size(190, 30)
$btn.Add_Click({
  foreach ($tb in @($mode, $f.Controls.Find('WSL_DISTRO', $false)[0], $f.Controls.Find('WSL_PROJECT_DIR', $false)[0], $f.Controls.Find('WIN_PYTHON', $false)[0], $f.Controls.Find('HOST', $false)[0], $f.Controls.Find('PORT', $false)[0])) {
    $values[$tb.Name] = $tb.Text.Trim()
  }
  $out = New-Object System.Collections.ArrayList
  foreach ($ln in $lines) {
    if ($ln -match '^\s*set\s+(\w+)=(.*)$' -and $values.ContainsKey($Matches[1])) {
      [void]$out.Add(('set ' + $Matches[1] + '=' + $values[$Matches[1]]))
    } else { [void]$out.Add($ln) }
  }
  Set-Content -Path $cfgPath -Value $out -Encoding Default
  $f.Close()
})
$f.Controls.Add($btn)

$f.AcceptButton = $btn
[void]$f.ShowDialog()
