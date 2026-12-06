import 'package:latlong2/latlong.dart';
import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/model/models.dart';
import 'package:watmap/frontend/theme/app_theme.dart';

typedef EndpointSearchCallback =
    void Function(RouteEndpoint endpoint, LatLng focusPoint, double zoom);

/// Modal bottom sheet allowing users to search both campus [Building]s and
/// indoor [Location] rooms (e.g. `B1 168`, `B1 271`).
Future<void> showMapSearchSheet({
  required BuildContext context,
  required MyMap map,
  required EndpointSearchCallback onSelected,
}) {
  return showModalBottomSheet<void>(
    context: context,
    isScrollControlled: true,
    useSafeArea: true,
    showDragHandle: true,
    builder: (sheetCtx) {
      return _SearchSheetBody(
        map: map,
        onSelected: (ep, pt, zoom) {
          Navigator.of(sheetCtx).pop();
          onSelected(ep, pt, zoom);
        },
      );
    },
  );
}

class _SearchSheetBody extends StatefulWidget {
  const _SearchSheetBody({required this.map, required this.onSelected});

  final MyMap map;
  final EndpointSearchCallback onSelected;

  @override
  State<_SearchSheetBody> createState() => _SearchSheetBodyState();
}

class _SearchSheetBodyState extends State<_SearchSheetBody> {
  final TextEditingController _controller = TextEditingController();
  String _query = '';

  @override
  void dispose() {
    _controller.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;
    final q = _query.trim().toLowerCase();

    final buildingsById = {
      for (final b in widget.map.buildings) b.id: b,
    };

    final matchingBuildings =
        widget.map.buildings
            .where((b) {
              if (q.isEmpty) return true;
              return b.name.toLowerCase().contains(q) ||
                  b.fullName.toLowerCase().contains(q);
            })
            .take(25)
            .toList();

    final matchingRooms =
        q.isEmpty
            ? widget.map.locations.where((l) => l.isRoom).take(15).toList()
            : widget.map.locations
                .where((l) {
                  if (!l.isRoom || l.buildingId == null) return false;
                  final b = buildingsById[l.buildingId!];
                  if (b == null) return false;
                  final fullRoom = '${b.name} ${l.roomCode ?? l.name}'.toLowerCase();
                  final compactRoom = '${b.name}${l.roomCode ?? ''}'.toLowerCase();
                  return fullRoom.contains(q) ||
                      compactRoom.contains(q) ||
                      (l.roomCode?.toLowerCase().contains(q) ?? false) ||
                      l.name.toLowerCase().contains(q);
                })
                .take(30)
                .toList();

    return DraggableScrollableSheet(
      expand: false,
      initialChildSize: 0.72,
      minChildSize: 0.45,
      maxChildSize: 0.92,
      builder: (context, scrollController) {
        return Padding(
          padding: const EdgeInsets.symmetric(horizontal: AppSpacing.md),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              TextField(
                controller: _controller,
                autofocus: true,
                decoration: InputDecoration(
                  hintText: 'Search buildings or rooms (e.g. B1 271, MC)',
                  prefixIcon: const Icon(Icons.search_rounded),
                  suffixIcon:
                      _query.isNotEmpty
                          ? IconButton(
                            tooltip: 'Clear',
                            icon: const Icon(Icons.close_rounded),
                            onPressed: () {
                              _controller.clear();
                              setState(() => _query = '');
                            },
                          )
                          : null,
                  border: OutlineInputBorder(
                    borderRadius: BorderRadius.circular(AppRadii.large),
                  ),
                ),
                onChanged: (v) => setState(() => _query = v),
              ),
              const SizedBox(height: AppSpacing.sm),
              Expanded(
                child: ListView(
                  controller: scrollController,
                  children: [
                    if (matchingRooms.isNotEmpty) ...[
                      Padding(
                        padding: const EdgeInsets.symmetric(
                          vertical: AppSpacing.xs,
                        ),
                        child: Text(
                          'Indoor Rooms',
                          style: textTheme.labelMedium?.copyWith(
                            color: colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      for (final room in matchingRooms)
                        if (buildingsById[room.buildingId] != null)
                          ListTile(
                            dense: true,
                            leading: CircleAvatar(
                              radius: 16,
                              backgroundColor: colorScheme.secondaryContainer,
                              foregroundColor: colorScheme.onSecondaryContainer,
                              child: const Icon(
                                Icons.meeting_room_outlined,
                                size: 16,
                              ),
                            ),
                            title: Text(
                              '${buildingsById[room.buildingId]!.name} ${room.roomCode ?? room.name}',
                              style: textTheme.bodyMedium?.copyWith(
                                fontWeight: FontWeight.w600,
                              ),
                            ),
                            subtitle: Text(
                              '${buildingsById[room.buildingId]!.fullName} · Floor ${room.floor}',
                            ),
                            onTap: () {
                              final b = buildingsById[room.buildingId]!;
                              widget.onSelected(
                                RoomEndpoint(b, room),
                                LatLng(room.lat, room.lng),
                                19.2,
                              );
                            },
                          ),
                    ],
                    if (matchingBuildings.isNotEmpty) ...[
                      Padding(
                        padding: const EdgeInsets.symmetric(
                          vertical: AppSpacing.xs,
                        ),
                        child: Text(
                          'Buildings',
                          style: textTheme.labelMedium?.copyWith(
                            color: colorScheme.primary,
                            fontWeight: FontWeight.w700,
                          ),
                        ),
                      ),
                      for (final b in matchingBuildings)
                        ListTile(
                          dense: true,
                          leading: CircleAvatar(
                            radius: 16,
                            backgroundColor: colorScheme.primaryContainer,
                            foregroundColor: colorScheme.onPrimaryContainer,
                            child: Text(
                              b.name.length > 3
                                  ? b.name.substring(0, 3)
                                  : b.name,
                              style: textTheme.labelSmall?.copyWith(
                                fontWeight: FontWeight.w700,
                              ),
                            ),
                          ),
                          title: Text(
                            '${b.name} — ${b.fullName}',
                            maxLines: 1,
                            overflow: TextOverflow.ellipsis,
                            style: textTheme.bodyMedium?.copyWith(
                              fontWeight: FontWeight.w600,
                            ),
                          ),
                          onTap: () {
                            widget.onSelected(
                              BuildingEndpoint(b),
                              LatLng(b.lat, b.lng),
                              17.8,
                            );
                          },
                        ),
                    ],
                    if (matchingRooms.isEmpty && matchingBuildings.isEmpty)
                      Padding(
                        padding: const EdgeInsets.all(AppSpacing.lg),
                        child: Center(
                          child: Text(
                            'No matching buildings or rooms found.',
                            style: textTheme.bodyMedium?.copyWith(
                              color: colorScheme.onSurfaceVariant,
                            ),
                          ),
                        ),
                      ),
                  ],
                ),
              ),
            ],
          ),
        );
      },
    );
  }
}
