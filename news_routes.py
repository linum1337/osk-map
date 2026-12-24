from flask import g,request,jsonify
import news_store,section_access

def register(app):
 @app.get('/api/industry-news')
 def news():
  try:page=int(request.args.get('page','1'))
  except ValueError:return jsonify(error='Некорректная страница'),400
  if not 1<=page<=100000:return jsonify(error='Некорректная страница'),400
  try:return jsonify(news_store.listing(page,request.args.get('category','industry')))
  except ValueError as e:return jsonify(error=str(e)),400
 @app.post('/api/admin/news/preview')
 def preview():
  file=request.files.get('file')
  if not file:return jsonify(error='Выберите файл новостей'),400
  try:return jsonify(news_store.preview(file.stream.read(10_000_001),file.filename or '',g.user['login'],request.form.get('category','auto')))
  except (ValueError,OSError) as e:return jsonify(error=str(e)),400
 @app.post('/api/admin/news/apply')
 def apply():
  body=request.get_json(silent=True)
  if not isinstance(body,dict) or body.get('confirm') is not True or not isinstance(body.get('token'),str):return jsonify(error='Подтвердите добавление выпуска'),400
  try:return jsonify(news_store.apply(body['token'],g.user['login']))
  except ValueError as e:return jsonify(error=str(e)),400
