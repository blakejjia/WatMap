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

  @override
  Widget build(BuildContext context) {
    return Form(
      key: formKey,
      child: Column(
        children: [
          /// LocationA ----------------------------
          Padding(
            padding: const EdgeInsets.all(8.0),
            child: Container(
              alignment: Alignment.centerLeft,
              child: const Text("BuildingA:", style: TextStyle(fontSize: 20)),
            ),
          ),
          TextFormField(
            controller: buildingAController,
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              labelText: 'Enter buildingA (e.g. MC, DC, QNC)',
            ),
            validator: (value) {
              if (value == null || value.trim().isEmpty) {
                return 'BuildingA is required';
              }
              if (value.trim().length > 6) {
                return 'Use building code indicated on map';
              }
              return null;
            },
          ),

          /// Floor A ----------------------------
          Padding(
            padding: const EdgeInsets.all(8.0),
            child: Container(
              alignment: Alignment.centerLeft,
              child: const Text("FloorA:", style: TextStyle(fontSize: 20)),
            ),
          ),
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              labelText: 'Select FloorA',
            ),
            value: floorA,
            items: List.generate(
              8,
              (index) => DropdownMenuItem(
                value: index.toString(),
                child: Text('Floor $index'),
              ),
            ),
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'FloorA is required';
              }
              return null;
            },
            onChanged: (value) {
              setState(() {
                floorA = value;
              });
            },
          ),

          /// Location B ----------------------------
          const Padding(padding: EdgeInsets.all(24.0), child: Divider()),
          Padding(
            padding: const EdgeInsets.all(8.0),
            child: Container(
              alignment: Alignment.centerLeft,
              child: const Text("BuildingB:", style: TextStyle(fontSize: 20)),
            ),
          ),
          TextFormField(
            controller: buildingBController,
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              labelText: 'Enter buildingB (e.g. MC, DC, QNC)',
            ),
            validator: (value) {
              if (value == null || value.trim().isEmpty) {
                return 'BuildingB is required';
              }
              if (value.trim().length > 6) {
                return 'Use building code indicated on map';
              }
              return null;
            },
          ),

          /// Floor B ----------------------------
          Padding(
            padding: const EdgeInsets.all(8.0),
            child: Container(
              alignment: Alignment.centerLeft,
              child: const Text("FloorB:", style: TextStyle(fontSize: 20)),
            ),
          ),
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              labelText: 'Select FloorB',
            ),
            value: floorB,
            items: List.generate(
              8,
              (index) => DropdownMenuItem(
                value: index.toString(),
                child: Text('Floor $index'),
              ),
            ),
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'FloorB is required';
              }
              return null;
            },
            onChanged: (value) {
              setState(() {
                floorB = value;
              });
            },
          ),

          /// PATH TYPE ----------------------------
          const Padding(padding: EdgeInsets.all(24.0), child: Divider()),
          Padding(
            padding: const EdgeInsets.all(8.0),
            child: Container(
              alignment: Alignment.centerLeft,
              child: const Text("Path Type:", style: TextStyle(fontSize: 20)),
            ),
          ),
          DropdownButtonFormField<String>(
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              labelText: 'Select Path Type',
            ),
            value: pathType,
            items: const [
              DropdownMenuItem(value: 'TUNNEL', child: Text('TUNNEL')),
              DropdownMenuItem(value: 'BRIDGE', child: Text('BRIDGE')),
              DropdownMenuItem(value: 'INSIDE', child: Text('INSIDE')),
              DropdownMenuItem(
                value: 'BRIEFLY_OUTSIDE',
                child: Text('BRIEFLY_OUTSIDE'),
              ),
              DropdownMenuItem(value: 'OUTSIDE', child: Text('OUTSIDE')),
            ],
            validator: (value) {
              if (value == null || value.isEmpty) {
                return 'Path Type is required';
              }
              return null;
            },
            onChanged: (value) {
              setState(() {
                pathType = value;
              });
            },
          ),
          const SizedBox(height: 16),
          TextFormField(
            controller: notesController,
            maxLines: 3,
            decoration: const InputDecoration(
              border: OutlineInputBorder(),
              labelText: 'Additional notes (optional)',
            ),
          ),

          /// Submit ----------------------------
          const Padding(padding: EdgeInsets.all(24.0), child: Divider()),
          ElevatedButton.icon(
            onPressed: _submit,
            icon: const Icon(Icons.open_in_new),
            label: const Text("Open GitHub Issue"),
          ),
        ],
      ),
    );
  }
}
