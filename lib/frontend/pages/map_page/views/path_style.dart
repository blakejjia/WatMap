import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/model/models.dart';

/// Semantic color for a [MyPath.pathType] following the two-tone MD3 rule:
/// - Protected indoor/underground/bridge passages -> [ColorScheme.primary]
/// - Exposed outdoor passages -> [ColorScheme.tertiary]
Color pathTypeColor(String? pathType, ColorScheme colorScheme) {
  return switch (pathType) {
    PATH_OUTSIDE || PATH_BRIEFLY_OUTSIDE => colorScheme.tertiary,
    _ => colorScheme.primary,
  };
}

/// Crisp, legend-free icon representing a [MyPath.pathType] used consistently
/// on both map midpoint micro-badges and the top-left route card.
class PathTypeIcon extends StatelessWidget {
  const PathTypeIcon({
    super.key,
    required this.pathType,
    required this.color,
    this.size = 14,
  });

  final String pathType;
  final Color color;
  final double size;

  @override
  Widget build(BuildContext context) {
    return switch (pathType) {
      PATH_BRIDGE => CustomPaint(
        size: Size.square(size),
        painter: _BridgeIconPainter(color: color),
      ),
      PATH_TUNNEL => CustomPaint(
        size: Size.square(size),
        painter: _TunnelIconPainter(color: color),
      ),
      PATH_STAIRS => Icon(Icons.stairs_outlined, size: size, color: color),
      PATH_ELEVATOR => Icon(Icons.elevator_outlined, size: size, color: color),
      PATH_OUTSIDE => Icon(
        Icons.directions_walk_rounded,
        size: size,
        color: color,
      ),
      PATH_BRIEFLY_OUTSIDE => Icon(
        Icons.umbrella_outlined,
        size: size,
        color: color,
      ),
      PATH_INSIDE => Icon(
        Icons.meeting_room_outlined,
        size: size,
        color: color,
      ),
      _ => Icon(Icons.route_rounded, size: size, color: color),
    };
  }
}

/// Minimalist arch-bridge silhouette (deck + arch + piers).
class _BridgeIconPainter extends CustomPainter {
  const _BridgeIconPainter({required this.color});

  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final stroke =
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = (size.width * 0.13).clamp(1.2, 2.2)
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round;

    final w = size.width;
    final h = size.height;

    // Top deck line
    canvas.drawLine(Offset(w * 0.08, h * 0.34), Offset(w * 0.92, h * 0.34), stroke);

    // Side piers
    canvas.drawLine(Offset(w * 0.18, h * 0.34), Offset(w * 0.18, h * 0.80), stroke);
    canvas.drawLine(Offset(w * 0.82, h * 0.34), Offset(w * 0.82, h * 0.80), stroke);

    // Arch underneath the deck
    final arch =
        Path()
          ..moveTo(w * 0.18, h * 0.78)
          ..quadraticBezierTo(w * 0.50, h * 0.28, w * 0.82, h * 0.78);
    canvas.drawPath(arch, stroke);
  }

  @override
  bool shouldRepaint(_BridgeIconPainter oldDelegate) =>
      oldDelegate.color != color;
}

/// Minimalist underground tunnel portal silhouette (arch opening + inner tracks).
class _TunnelIconPainter extends CustomPainter {
  const _TunnelIconPainter({required this.color});

  final Color color;

  @override
  void paint(Canvas canvas, Size size) {
    final stroke =
        Paint()
          ..color = color
          ..style = PaintingStyle.stroke
          ..strokeWidth = (size.width * 0.13).clamp(1.2, 2.2)
          ..strokeCap = StrokeCap.round
          ..strokeJoin = StrokeJoin.round;

    final w = size.width;
    final h = size.height;

    // Outer tunnel arch portal
    final portal =
        Path()
          ..moveTo(w * 0.14, h * 0.82)
          ..lineTo(w * 0.14, h * 0.50)
          ..arcToPoint(
            Offset(w * 0.86, h * 0.50),
            radius: Radius.circular(w * 0.36),
          )
          ..lineTo(w * 0.86, h * 0.82);
    canvas.drawPath(portal, stroke);

    // Perspective inner path lines disappearing into the tunnel
    canvas.drawLine(Offset(w * 0.34, h * 0.82), Offset(w * 0.45, h * 0.46), stroke);
    canvas.drawLine(Offset(w * 0.66, h * 0.82), Offset(w * 0.55, h * 0.46), stroke);
  }

  @override
  bool shouldRepaint(_TunnelIconPainter oldDelegate) =>
      oldDelegate.color != color;
}
