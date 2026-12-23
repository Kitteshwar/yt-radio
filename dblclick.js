// osascript -l JavaScript dblclick.js X Y : double-click there, then put the pointer back
ObjC.import('CoreGraphics'); ObjC.import('Foundation');
function run(a) {
  const pt = $.CGPointMake(Number(a[0]), Number(a[1]));
  const old = $.CGEventGetLocation($.CGEventCreate(null));
  const send = (type, p, n) => { const e = $.CGEventCreateMouseEvent(null, type, p, 0); $.CGEventSetIntegerValueField(e, 1, n); $.CGEventPost(0, e); $.NSThread.sleepForTimeInterval(0.04); };
  send(5, pt, 0);
  for (const n of [1, 2]) { send(1, pt, n); send(2, pt, n); }
  $.NSThread.sleepForTimeInterval(0.1); send(5, old, 0);
  return 'clicked';
}
