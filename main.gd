extends Node2D

const ROOM := Rect2(48, 62, 864, 410)
const PLAYER_SPEED := 245.0
const APPLIANCES := [
	{"name":"چراغ سقف","pos":Vector2(180,145)},
	{"name":"تلویزیون","pos":Vector2(760,165)},
	{"name":"اتو","pos":Vector2(250,385)},
	{"name":"مایکروفر","pos":Vector2(690,385)}
]
var player := Vector2(470,300)
var pez := Vector2(790,300)
var items_on := [true,true,true,true]
var game_started := false
var won := false
var caught := false
var dialogue := "سه‌شنبه‌ست... پزشکیان مهمون خونه‌مونه! همه‌چی آرومه؟"
var dialog_time := 5.0
var score := 0
var music_player: AudioStreamPlayer
var music_playback: AudioStreamGeneratorPlayback
var phase := 0.0
var touch_dir := Vector2.ZERO
var touch_active := false

func _ready() -> void:
	_setup_music()
	queue_redraw()

func _setup_music() -> void:
	var stream := AudioStreamGenerator.new()
	stream.mix_rate = 22050
	stream.buffer_length = 0.4
	music_player = AudioStreamPlayer.new()
	music_player.stream = stream
	music_player.volume_db = -20.0
	add_child(music_player)
	music_player.play()
	music_playback = music_player.get_stream_playback() as AudioStreamGeneratorPlayback

func _process(delta: float) -> void:
	if music_playback:
		var frames := music_playback.get_frames_available()
		if frames > 0:
			var samples := PackedVector2Array()
			for i in range(frames):
				var t := phase
				var melody := sin(t * TAU * 220.0) * 0.045 + sin(t * TAU * 330.0) * 0.025 + sin(t * TAU * 165.0) * 0.02
				samples.append(Vector2(melody, melody))
				phase += 1.0 / 22050.0
			music_playback.push_buffer(samples)
	if not game_started or won or caught:
		if dialog_time > 0:
			dialog_time -= delta
		queue_redraw()
		return
	var dir := touch_dir
	if Input.is_action_pressed("ui_left") or Input.is_key_pressed(KEY_A): dir.x -= 1
	if Input.is_action_pressed("ui_right") or Input.is_key_pressed(KEY_D): dir.x += 1
	if Input.is_action_pressed("ui_up") or Input.is_key_pressed(KEY_W): dir.y -= 1
	if Input.is_action_pressed("ui_down") or Input.is_key_pressed(KEY_S): dir.y += 1
	if dir.length() > 0:
		player += dir.normalized() * PLAYER_SPEED * delta
	player.x = clamp(player.x, ROOM.position.x+22, ROOM.end.x-22)
	player.y = clamp(player.y, ROOM.position.y+28, ROOM.end.y-25)
	var active := count_active()
	if active > 0:
		pez += (player-pez).normalized() * (105.0 + active*22.0) * delta
		if pez.distance_to(player) < 32:
			caught = true
			dialogue = "پزشکیان: «گفتم خاموشش کن! 😂»  دوباره تلاش کن!"
			dialog_time = 9
	else:
		pez += Vector2(sin(Time.get_ticks_msec()*0.001)*22, cos(Time.get_ticks_msec()*0.0013)*18) * delta
		if not won:
			won = true
			dialogue = "آفرین! همه وسایل خاموشن؛ سه‌شنبه رو نجات دادی! 🏆"
			dialog_time = 10
	queue_redraw()

func count_active() -> int:
	var total := 0
	for state in items_on:
		if state: total += 1
	return total

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_ENTER or event.keycode == KEY_SPACE:
			if not game_started or won or caught:
				_restart()
			else:
				_toggle_nearest()
		if event.keycode == KEY_E:
			_toggle_nearest()
	if event is InputEventScreenTouch:
		if event.pressed:
			_touch_press(event.position)
		else:
			touch_dir = Vector2.ZERO
			touch_active = false
	if event is InputEventScreenDrag and touch_active:
		_touch_move(event.position)

func _touch_press(pos: Vector2) -> void:
	var p := pos * Vector2(960.0/ get_viewport_rect().size.x, 540.0/get_viewport_rect().size.y)
	if not game_started or won or caught:
		_restart()
		return
	if Rect2(800,445,130,80).has_point(p):
		_toggle_nearest()
	elif p.x < 210 and p.y > 390:
		touch_active = true
		_touch_move(p)
	else:
		touch_active = true
		touch_dir = (p-player).normalized()

func _touch_move(pos: Vector2) -> void:
	var p := pos * Vector2(960.0/get_viewport_rect().size.x, 540.0/get_viewport_rect().size.y)
	touch_dir = (p-player).normalized()

func _toggle_nearest() -> void:
	var closest := -1
	var distance := 99999.0
	for i in range(APPLIANCES.size()):
		var d: float = player.distance_to(APPLIANCES[i].pos)
		if d < distance:
			distance = d
			closest = i
	if closest >= 0 and distance < 95:
		items_on[closest] = not items_on[closest]
		score += 10
		dialogue = APPLIANCES[closest].name + (" خاموش شد! آفرین 😎" if not items_on[closest] else " روشن شد... وای نه! 😅")
		dialog_time = 3.0
	else:
		dialogue = "برو نزدیک یکی از وسایل و دکمه خاموش کن رو بزن!"
		dialog_time = 3.0

func _restart() -> void:
	player = Vector2(470,300)
	pez = Vector2(790,300)
	items_on = [true,true,true,true]
	game_started = true
	won = false
	caught = false
	score = 0
	dialogue = "پزشکیان اومده! قبل از اینکه پیدات کنه برق‌ها رو خاموش کن!"
	dialog_time = 5.0

func _draw() -> void:
	draw_rect(Rect2(Vector2.ZERO,Vector2(960,540)),Color("#111827"))
	draw_rect(ROOM,Color("#263746"))
	# Persian cozy room, floor tiles
	for x in range(60,900,72):
		draw_line(Vector2(x,250),Vector2(x,470),Color("#314654"),1)
	for y in range(260,470,55):
		draw_line(Vector2(50,y),Vector2(910,y),Color("#314654"),1)
	draw_rect(Rect2(48,62,864,22),Color("#577184"))
	draw_rect(Rect2(48,62,22,410),Color("#577184"))
	draw_rect(Rect2(890,62,22,410),Color("#577184"))
	draw_string(ThemeDB.fallback_font,Vector2(72,45),"سه‌شنبه: پزشکیان اومده خونه!",HORIZONTAL_ALIGNMENT_LEFT, -1, 25,Color("#eaf5ff"))
	draw_string(ThemeDB.fallback_font,Vector2(700,45),"امتیاز: "+str(score),HORIZONTAL_ALIGNMENT_LEFT,-1,20,Color("#a8e6cf"))
	# Furniture
	draw_rect(Rect2(95,210,165,65),Color("#7b5137"))
	draw_rect(Rect2(105,220,145,45),Color("#b8794e"))
	draw_rect(Rect2(600,215,205,72),Color("#6b4d7e"))
	draw_rect(Rect2(615,225,175,48),Color("#9272a7"))
	draw_rect(Rect2(620,300,125,55),Color("#825b39"))
	draw_rect(Rect2(635,310,95,35),Color("#c18b53"))
	for i in range(APPLIANCES.size()):
		var a: Dictionary = APPLIANCES[i]
		var pos: Vector2 = a.pos
		var active: bool = items_on[i]
		draw_circle(pos,25,Color("#f5b942") if active else Color("#5e7d79"))
		draw_circle(pos,16,Color("#fff2a6") if active else Color("#263746"))
		draw_string(ThemeDB.fallback_font,pos+Vector2(-45,40),str(a.name),HORIZONTAL_ALIGNMENT_CENTER,90,14,Color("#ffffff"))
		draw_string(ThemeDB.fallback_font,pos+Vector2(-15,5),"ON" if active else "OFF",HORIZONTAL_ALIGNMENT_CENTER,30,12,Color("#20242b"))
	# Pez cartoon avatar
	draw_circle(pez+Vector2(0,0),24,Color("#d6a77a"))
	draw_rect(Rect2(pez.x-22,pez.y+18,44,32),Color("#e9e9e9"))
	draw_circle(pez+Vector2(-8,-4),3,Color("#202020"))
	draw_circle(pez+Vector2(8,-4),3,Color("#202020"))
	draw_line(pez+Vector2(-7,8),pez+Vector2(7,8),Color("#7b3b32"),2)
	draw_string(ThemeDB.fallback_font,pez+Vector2(-55,-35),"پزشکیان",HORIZONTAL_ALIGNMENT_CENTER,110,15,Color("#ffcf76"))
	# Player avatar
	draw_circle(player,18,Color("#71d5ff"))
	draw_circle(player+Vector2(-5,-3),2.5,Color("#112233"))
	draw_circle(player+Vector2(5,-3),2.5,Color("#112233"))
	draw_rect(Rect2(player.x-16,player.y+13,32,20),Color("#4b8de0"))
	draw_string(ThemeDB.fallback_font,player+Vector2(-30,43),"تو",HORIZONTAL_ALIGNMENT_CENTER,60,14,Color("#bdeaff"))
	# HUD / dialogue panel
	draw_rect(Rect2(35,475,890,52),Color("#0b1220"))
	draw_rect(Rect2(35,475,890,2),Color("#68d6e8"))
	draw_string(ThemeDB.fallback_font,Vector2(55,507),dialogue,HORIZONTAL_ALIGNMENT_LEFT,850,18,Color("#f3f7ff"))
	if not game_started:
		_draw_overlay("سه‌شنبه اومده خونه! 😂","وسایل برقی روشن باشن، پزشکیان می‌افته دنبالت!","برای شروع لمس کن یا Enter بزن")
	elif won or caught:
		_draw_overlay("🏆 برنده شدی!" if won else "گرفتت! 😂",dialogue,"برای بازی دوباره لمس کن یا Enter بزن")
	# Touch buttons
	if game_started and not won and not caught:
		draw_circle(Vector2(112,435),34,Color("#344b65"))
		draw_string(ThemeDB.fallback_font,Vector2(82,442),"حرکت",HORIZONTAL_ALIGNMENT_CENTER,60,16,Color.WHITE)
		draw_rect(Rect2(800,445,130,70),Color("#176b62"))
		draw_string(ThemeDB.fallback_font,Vector2(818,487),"خاموش کن (E)",HORIZONTAL_ALIGNMENT_CENTER,105,16,Color.WHITE)

func _draw_overlay(title: String, subtitle: String, hint: String) -> void:
	draw_rect(Rect2(160,115,640,300),Color(0.03,0.06,0.1,0.92))
	draw_rect(Rect2(160,115,640,4),Color("#68d6e8"))
	draw_string(ThemeDB.fallback_font,Vector2(210,190),title,HORIZONTAL_ALIGNMENT_CENTER,540,32,Color("#ffcf76"))
	draw_string(ThemeDB.fallback_font,Vector2(210,255),subtitle,HORIZONTAL_ALIGNMENT_CENTER,540,20,Color("#f3f7ff"))
	draw_string(ThemeDB.fallback_font,Vector2(210,340),hint,HORIZONTAL_ALIGNMENT_CENTER,540,18,Color("#8ce5dc"))
