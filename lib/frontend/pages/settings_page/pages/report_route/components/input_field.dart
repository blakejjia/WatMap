part of '../report_route_page.dart';

class _InputField extends StatefulWidget {
  const _InputField();

  @override
  _InputFieldState createState() => _InputFieldState();
}

class _InputFieldState extends State<_InputField> {
  final GlobalKey<FormState> formKey = GlobalKey<FormState>();

  final TextEditingController buildingAController = TextEditingController();
  final TextEditingController buildingBController = TextEditingController();
  final TextEditingController notesController = TextEditingController();

  String? floorA;
  String? floorB;
  String? pathType;

  @override
  void dispose() {
    buildingAController.dispose();
    buildingBController.dispose();
    notesController.dispose();
    super.dispose();
  }

  Future<void> _submit() async {
    if (!(formKey.currentState?.validate() ?? false)) return;

    final issueService = getIt<GitHubIssueService>();
    final uri = issueService.buildRouteReportUri(
      buildingA: buildingAController.text,
      floorA: floorA ?? '',
      buildingB: buildingBController.text,
      floorB: floorB ?? '',
      pathType: pathType ?? '',
      notes: notesController.text,
    );

    final launched = await issueService.openIssue(uri);
    if (!mounted) return;

    if (launched) {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text('Opened GitHub to submit your route report.'),
        ),
      );
    } else {
      ScaffoldMessenger.of(context).showSnackBar(
        const SnackBar(
          content: Text(
            'Could not open browser. Visit github.com/blakejjia/WatMap/issues',
          ),
        ),
      );
    }
  }

  Widget _sectionHeader(BuildContext context, String text) {
    final colorScheme = Theme.of(context).colorScheme;
    final textTheme = Theme.of(context).textTheme;

    return Padding(
      padding: const EdgeInsets.only(bottom: AppSpacing.sm),
      child: Text(
        text,
        style: textTheme.titleMedium?.copyWith(
          color: colorScheme.primary,
          fontWeight: FontWeight.w600,
        ),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    return Form(
      key: formKey,
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.stretch,
        children: [
          _sectionHeader(context, 'Start location'),
          TextFormField(
            controller: buildingAController,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(
              labelText: 'Building code',
              hintText: 'e.g. MC, DC, QNC',
            ),
            validator: (value) {
              if (value == null || value.trim().isEmpty) {
                return 'Start building is required';
              }
              if (value.trim().length > 6) {
                return 'Use the building code shown on the map';
              }
              return null;
            },
          ),
          const SizedBox(height: AppSpacing.md),
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(labelText: 'Floor'),
            initialValue: floorA,
            items: List.generate(
              8,
              (index) => DropdownMenuItem(
                value: index.toString(),
                child: Text('Floor $index'),
              ),
            ),
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'Start floor is required';
              }
              return null;
            },
            onChanged: (value) => setState(() => floorA = value),
          ),

          const Padding(
            padding: EdgeInsets.symmetric(vertical: AppSpacing.lg),
            child: Divider(),
          ),

          _sectionHeader(context, 'Destination'),
          TextFormField(
            controller: buildingBController,
            textCapitalization: TextCapitalization.characters,
            decoration: const InputDecoration(
              labelText: 'Building code',
              hintText: 'e.g. MC, DC, QNC',
            ),
            validator: (value) {
              if (value == null || value.trim().isEmpty) {
                return 'Destination building is required';
              }
              if (value.trim().length > 6) {
                return 'Use the building code shown on the map';
              }
              return null;
            },
          ),
          const SizedBox(height: AppSpacing.md),
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(labelText: 'Floor'),
            initialValue: floorB,
            items: List.generate(
              8,
              (index) => DropdownMenuItem(
                value: index.toString(),
                child: Text('Floor $index'),
              ),
            ),
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'Destination floor is required';
              }
              return null;
            },
            onChanged: (value) => setState(() => floorB = value),
          ),

          const Padding(
            padding: EdgeInsets.symmetric(vertical: AppSpacing.lg),
            child: Divider(),
          ),

          _sectionHeader(context, 'Path details'),
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(labelText: 'Path type'),
            initialValue: pathType,
            items: const [
              DropdownMenuItem(value: 'TUNNEL', child: Text('Tunnel')),
              DropdownMenuItem(value: 'BRIDGE', child: Text('Bridge')),
              DropdownMenuItem(value: 'INSIDE', child: Text('Inside')),
              DropdownMenuItem(
                value: 'BRIEFLY_OUTSIDE',
                child: Text('Briefly outside'),
              ),
              DropdownMenuItem(value: 'OUTSIDE', child: Text('Outside')),
            ],
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'Path type is required';
              }
              return null;
            },
            onChanged: (value) => setState(() => pathType = value),
          ),
          const SizedBox(height: AppSpacing.md),
          TextFormField(
            controller: notesController,
            minLines: 2,
            maxLines: 4,
            decoration: const InputDecoration(
              labelText: 'Additional notes (optional)',
              hintText: 'Landmarks, door access, or directions',
              alignLabelWithHint: true,
            ),
          ),

          const SizedBox(height: AppSpacing.lg),
          Align(
            alignment: Alignment.centerRight,
            child: FilledButton.icon(
              onPressed: _submit,
              icon: const Icon(Icons.open_in_new_rounded),
              label: const Text('Open GitHub Issue'),
            ),
          ),
        ],
      ),
    );
  }
}
