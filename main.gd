extends Node2D

# سه‌شنبه — یک بازی کمدیِ فرار و خاموش‌کردن وسایل
const W := 960.0
const H := 540.0
const ROOM := Rect2(42, 72, 876, 390)
const PLAYER_SPEED := 255.0
const INTERACT_RANGE := 88.0
const GAME_TIME := 75.0

const APPLIANCES := [
	{"name":"چراغ سقف","pos":Vector2(185,145),"kind":"lamp"},
	{"name":"تلویزیون","pos":Vector2(755,165),"kind":"tv"},
	{"name":"اتو","pos":Vector2(250,385),"kind":"iron"},
	{"name":"مایکروفر","pos":Vector2(690,385),"kind":"micro"},
	{"name":"پنکه","pos":Vector2(465,185),"kind":"fan"}
]

var player := Vector2(475, 300)
var pez := Vector2(820, 300)
var appliance_on := [true,true,true,true,true]
var state := "menu" # menu, play, win, lose
var elapsed := 0.0
var remaining := GAME_TIME
var score := 0
var alert := 0.0
var pulse := 0.0
var dialog := "سه‌شنبه‌ست؛ مهمون ویژه رسیده. برق‌ها رو خاموش کن!"
var dialog_left := 5.0
var move_touch := Vector2.ZERO
var touch_move_active := false
var particles: Array[Dictionary] = []
var music_player: AudioStreamPlayer
var music_playback: AudioStreamGeneratorPlayback
var music_phase := 0.0
var nearest_index := -1

func _ready() -> void:
	_setup_music()
	queue_redraw()

func _setup_music() -> void:
	var stream := AudioStreamGenerator.new()
	stream.mix_rate = 22050
	stream.buffer_length = 0.35
	music_player = AudioStreamPlayer.new()
	music_player.stream = stream
	music_player.volume_db = -25.0
	add_child(music_player)
	music_player.play()
	music_playback = music_player.get_stream_playback() as AudioStreamGeneratorPlayback

func _process(delta: float) -> void:
	elapsed += delta
	pulse = (sin(elapsed * 3.2) + 1.0) * 0.5
	if music_playback:
		var frames := music_playback.get_frames_available()
		if frames > 0:
			var samples := PackedVector2Array()
			for i in range(frames):
				var t := music_phase
				var note := sin(t * TAU * 196.0) * 0.026 + sin(t * TAU * 246.94) * 0.018 + sin(t * TAU * 293.66) * 0.012
				if state == "play":
					note += sin(t * TAU * (110.0 + alert * 65.0)) * 0.012
				samples.append(Vector2(note, note))
				music_phase += 1.0 / 22050.0
			music_playback.push_buffer(samples)

	if dialog_left > 0.0:
		dialog_left -= delta

	for i in range(particles.size() - 1, -1, -1):
		var p: Dictionary = particles[i]
		p["pos"] = p["pos"] + p["vel"] * delta
		p["life"] = p["life"] - delta
		particles[i] = p
		if p["life"] <= 0.0:
			particles.remove_at(i)

	if state == "play":
		remaining -= delta
		if remaining <= 0:
			remaining = 0
			_finish(false, "وقت تموم شد! سه‌شنبه بعدی دوباره تلاش کن 😅")
		_move_player(delta)
		var active := _active_count()
		var chase_speed := 92.0 + active * 27.0 + alert * 40.0
		if active > 0:
			pez += (player - pez).normalized() * chase_speed * delta
			alert = min(1.0, alert + delta * (0.025 + active * 0.012))
		else:
			pez += Vector2(sin(elapsed * 1.3) * 18.0, cos(elapsed * 1.7) * 13.0) * delta
			alert = max(0.0, alert - delta * 0.25)
		pez.x = clamp(pez.x, ROOM.position.x + 30, ROOM.end.x - 30)
		pez.y = clamp(pez.y, ROOM.position.y + 35, ROOM.end.y - 28)
		if pez.distance_to(player) < 34.0:
			_finish(false, "پزشکیان رسید! «خاموششون نکردی؟!» 😂")
		if _active_count() == 0:
			_finish(true, "همه وسایل خاموش شدن؛ سه‌شنبه رو نجات دادی! 🏆")
	nearest_index = _nearest_appliance()
	queue_redraw()

func _move_player(delta: float) -> void:
	var d := move_touch
	if Input.is_action_pressed("ui_left") or Input.is_key_pressed(KEY_A): d.x -= 1
	if Input.is_action_pressed("ui_right") or Input.is_key_pressed(KEY_D): d.x += 1
	if Input.is_action_pressed("ui_up") or Input.is_key_pressed(KEY_W): d.y -= 1
	if Input.is_action_pressed("ui_down") or Input.is_key_pressed(KEY_S): d.y += 1
	if d.length() > 0:
		player += d.normalized() * PLAYER_SPEED * delta
	player.x = clamp(player.x, ROOM.position.x + 25, ROOM.end.x - 25)
	player.y = clamp(player.y, ROOM.position.y + 36, ROOM.end.y - 30)

func _active_count() -> int:
	var n := 0
	for v in appliance_on:
		if v: n += 1
	return n

func _nearest_appliance() -> int:
	var idx := -1
	var best := 99999.0
	for i in range(APPLIANCES.size()):
		var dist: float = player.distance_to(APPLIANCES[i]["pos"])
		if dist < best:
			best = dist
			idx = i
	return idx if best <= INTERACT_RANGE else -1

func _interact() -> void:
	if state != "play":
		return
	var idx := _nearest_appliance()
	if idx < 0:
		_set_dialog("یه کم نزدیک‌تر شو تا بتونی خاموشش کنی!", 2.4)
		_spawn_particles(player, Color("#ffd166"), 5)
		return
	if appliance_on[idx]:
		appliance_on[idx] = false
		score += 100 + int(remaining * 2)
		alert = max(0.0, alert - 0.18)
		_set_dialog(str(APPLIANCES[idx]["name"]) + " خاموش شد! +امتیاز ✨", 2.5)
		_spawn_particles(APPLIANCES[idx]["pos"], Color("#67e8c5"), 16)
	else:
		_set_dialog("این یکی از قبل خاموشه 😎", 1.8)

func _start_game() -> void:
	player = Vector2(475,300)
	pez = Vector2(820,300)
	appliance_on = [true,true,true,true,true]
	state = "play"
	remaining = GAME_TIME
	score = 0
	alert = 0.0
	_set_dialog("بدو! پنج وسیله رو خاموش کن؛ مراقب مهمون باش!", 4.0)

func _finish(victory: bool, message: String) -> void:
	if state != "play":
		return
	state = "win" if victory else "lose"
	if victory:
		score += int(remaining * 25)
		_spawn_particles(Vector2(480,260), Color("#ffd166"), 55)
	_set_dialog(message, 7.0)

func _set_dialog(message: String, duration: float) -> void:
	dialog = message
	dialog_left = duration

func _spawn_particles(pos: Vector2, color: Color, amount: int) -> void:
	for i in range(amount):
		var angle := randf() * TAU
		var speed := randf_range(45.0, 170.0)
		particles.append({"pos":pos,"vel":Vector2(cos(angle),sin(angle))*speed,"life":randf_range(0.35,0.9),"max":0.9,"color":color,"r":randf_range(2.0,5.0)})

func _unhandled_input(event: InputEvent) -> void:
	if event is InputEventKey and event.pressed and not event.echo:
		if event.keycode == KEY_ENTER or event.keycode == KEY_SPACE:
			if state != "play": _start_game()
			else: _interact()
		if event.keycode == KEY_E: _interact()
		if event.keycode == KEY_ESCAPE and state == "play":
			state = "menu"
	if event is InputEventScreenTouch:
		var p := _to_canvas(event.position)
		if event.pressed:
			if state != "play":
				_start_game()
			elif Rect2(790,440,140,80).has_point(p):
				_interact()
			elif p.x < 220 and p.y > 365:
				touch_move_active = true
				_touch_direction(p)
			else:
				touch_move_active = true
				move_touch = (p-player).normalized()
		else:
			move_touch = Vector2.ZERO
			touch_move_active = false
	if event is InputEventScreenDrag and touch_move_active:
		_touch_direction(_to_canvas(event.position))

func _to_canvas(p: Vector2) -> Vector2:
	var s := get_viewport_rect().size
	return Vector2(p.x * W / s.x, p.y * H / s.y)

func _touch_direction(p: Vector2) -> void:
	move_touch = (p-player).normalized()

func _draw() -> void:
	# Night-blue cinematic backdrop
	draw_rect(Rect2(0,0,W,H), Color("#0b1220"))
	draw_circle(Vector2(830,80), 150, Color(0.12,0.22,0.34,0.22))
	draw_circle(Vector2(130,500), 180, Color(0.04,0.42,0.45,0.12))
	# Room frame + floor
	draw_rect(ROOM, Color("#182b3a"))
	draw_rect(Rect2(ROOM.position.x,ROOM.position.y,ROOM.size.x,8), Color("#547286"))
	draw_rect(Rect2(ROOM.position.x,ROOM.position.y,8,ROOM.size.y), Color("#547286"))
	draw_rect(Rect2(ROOM.end.x-8,ROOM.position.y,8,ROOM.size.y), Color("#547286"))
	for x in range(60,900,72):
		draw_line(Vector2(x,270),Vector2(x,460),Color("#233b4b"),1)
	for y in range(275,460,48):
		draw_line(Vector2(50,y),Vector2(910,y),Color("#233b4b"),1)
	# Decorative window
	draw_rect(Rect2(340,82,220,90),Color("#243e54"))
	draw_rect(Rect2(350,92,200,70),Color("#102236"))
	draw_line(Vector2(450,92),Vector2(450,162),Color("#5e829b"),3)
	draw_line(Vector2(350,127),Vector2(550,127),Color("#5e829b"),3)
	draw_circle(Vector2(510,110),12,Color("#dcecff"))
	# Furniture
	draw_rect(Rect2(80,225,175,70),Color("#704b38"))
	draw_rect(Rect2(90,235,155,50),Color("#a66e4b"))
	draw_rect(Rect2(610,220,205,74),Color("#443c70"))
	draw_rect(Rect2(625,230,175,52),Color("#65599a"))
	draw_rect(Rect2(620,305,120,54),Color("#765135"))
	draw_rect(Rect2(632,315,96,34),Color("#b98450"))
	# Appliance glow, props and label
	for i in range(APPLIANCES.size()):
		var a: Dictionary = APPLIANCES[i]
		var pos: Vector2 = a["pos"]
		var active: bool = appliance_on[i]
		var glow := Color("#ffc857") if active else Color("#4b6578")
		draw_circle(pos, 33 + pulse * 3 if active else 27, Color(glow,0.12))
		draw_circle(pos, 24, glow)
		draw_circle(pos, 15, Color("#fff1b8") if active else Color("#203442"))
		draw_string(ThemeDB.fallback_font,pos+Vector2(-55,42),str(a["name"]),HORIZONTAL_ALIGNMENT_CENTER,110,14,Color("#edf7ff"))
		draw_string(ThemeDB.fallback_font,pos+Vector2(-16,5),"ON" if active else "OFF",HORIZONTAL_ALIGNMENT_CENTER,32,11,Color("#152333"))
	# Cartoon Pez
	_draw_character(pez, false)
	draw_string(ThemeDB.fallback_font,pez+Vector2(-58,-38),"پزشکیان",HORIZONTAL_ALIGNMENT_CENTER,116,15,Color("#ffd166"))
	# Player
	_draw_character(player, true)
	draw_string(ThemeDB.fallback_font,player+Vector2(-30,43),"تو",HORIZONTAL_ALIGNMENT_CENTER,60,14,Color("#a9e8ff"))
	# Interaction ring
	if state == "play" and nearest_index >= 0:
		draw_arc(APPLIANCES[nearest_index]["pos"],36,0,TAU,32,Color("#67e8c5"),2.5)
	# Particles
	for p in particles:
		var alpha: float = clamp(p["life"] / p["max"],0.0,1.0)
		draw_circle(p["pos"],p["r"]*alpha,Color(p["color"],alpha))
	# HUD
	draw_rect(Rect2(24,18,912,43),Color("#101d2c"))
	draw_rect(Rect2(24,18,912,2),Color("#55d6e8"))
	draw_string(ThemeDB.fallback_font,Vector2(42,47),"سه‌شنبه | عملیات خاموشی",HORIZONTAL_ALIGNMENT_LEFT,300,21,Color("#eaf5ff"))
	draw_string(ThemeDB.fallback_font,Vector2(635,46),"امتیاز  "+str(score),HORIZONTAL_ALIGNMENT_LEFT,120,18,Color("#67e8c5"))
	draw_string(ThemeDB.fallback_font,Vector2(790,46),"⏱ "+str(int(remaining)),HORIZONTAL_ALIGNMENT_LEFT,100,18,Color("#ffd166"))
	# Alert meter
	draw_rect(Rect2(42,480,230,10),Color("#263b4e"))
	draw_rect(Rect2(42,480,230*alert,10),Color("#ff6b6b"))
	draw_string(ThemeDB.fallback_font,Vector2(42,473),"حواست به مهمون باشه!",HORIZONTAL_ALIGNMENT_LEFT,230,13,Color("#ffb0b0"))
	# Dialogue box
	draw_rect(Rect2(290,472,640,48),Color("#101d2c"))
	draw_rect(Rect2(290,472,640,2),Color("#55d6e8"))
	draw_string(ThemeDB.fallback_font,Vector2(310,502),dialog,HORIZONTAL_ALIGNMENT_LEFT,600,17,Color("#f3f7ff"))
	# Touch HUD
	if state == "play":
		draw_circle(Vector2(115,420),38,Color(0.18,0.31,0.43,0.85))
		draw_circle(Vector2(115,420),24,Color(0.28,0.45,0.57,0.65))
		draw_string(ThemeDB.fallback_font,Vector2(82,425),"حرکت",HORIZONTAL_ALIGNMENT_CENTER,66,15,Color.WHITE)
		draw_rect(Rect2(790,438,140,72),Color("#176b62"))
		draw_rect(Rect2(790,438,140,3),Color("#67e8c5"))
		draw_string(ThemeDB.fallback_font,Vector2(805,481),"خاموش کن  E",HORIZONTAL_ALIGNMENT_CENTER,110,16,Color.WHITE)
	if state == "menu":
		_draw_overlay("سه‌شنبه: مهمون دردسرساز!","پنج وسیله روشنه؛ خاموششون کن قبل از اینکه پزشکیان بگیرتت.","برای شروع لمس کن  •  Enter")
	elif state == "win":
		_draw_overlay("سه‌شنبه نجات پیدا کرد! 🏆","امتیاز نهایی: "+str(score)+"   |   تو قهرمان خاموشی هستی","برای بازی دوباره لمس کن")
	elif state == "lose":
		_draw_overlay("گرفتت! 😂","امتیاز: "+str(score)+"   |   این دفعه زودتر خاموش کن","برای تلاش دوباره لمس کن")

func _draw_character(pos: Vector2, is_player: bool) -> void:
	var skin := Color("#d8ad88") if is_player else Color("#c9966d")
	var shirt := Color("#38a9e8") if is_player else Color("#f0eee8")
	draw_circle(pos+Vector2(0,23),19,Color(0,0,0,0.18))
	draw_rect(Rect2(pos.x-15,pos.y+12,30,27),shirt)
	draw_circle(pos,19,skin)
	draw_circle(pos+Vector2(-6,-3),2.6,Color("#17212d"))
	draw_circle(pos+Vector2(6,-3),2.6,Color("#17212d"))
	draw_arc(pos+Vector2(0,5),6,0.15,PI-0.15,12,Color("#7d3e35"),2)
	if not is_player:
		draw_arc(pos+Vector2(0,-8),19,PI,TAU,16,Color("#e5e8ec"),5)
		draw_line(pos+Vector2(-14,6),pos+Vector2(14,6),Color("#e5e8ec"),2)

func _draw_overlay(title: String, subtitle: String, hint: String) -> void:
	draw_rect(Rect2(145,112,670,300),Color(0.025,0.055,0.09,0.94))
	draw_rect(Rect2(145,112,670,4),Color("#55d6e8"))
	draw_rect(Rect2(160,127,640,270),Color(0.08,0.13,0.19,0.6))
	draw_string(ThemeDB.fallback_font,Vector2(205,195),title,HORIZONTAL_ALIGNMENT_CENTER,550,31,Color("#ffd166"))
	draw_string(ThemeDB.fallback_font,Vector2(205,258),subtitle,HORIZONTAL_ALIGNMENT_CENTER,550,20,Color("#f3f7ff"))
	draw_string(ThemeDB.fallback_font,Vector2(205,340),hint,HORIZONTAL_ALIGNMENT_CENTER,550,18,Color("#67e8c5"))
	draw_string(ThemeDB.fallback_font,Vector2(205,375),"WASD / جهت‌ها برای حرکت  •  E برای خاموش کردن",HORIZONTAL_ALIGNMENT_CENTER,550,15,Color("#a9c5d9"))
