import 'package:flutter/material.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/main.dart';

part 'components/input_field.dart';

class ReportRoutePage extends StatelessWidget {
  const ReportRoutePage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text("New route")),
      body: Center(
        child: ConstrainedBox(
          constraints: const BoxConstraints(maxWidth: 720),
          child: ListView(
            padding: const EdgeInsets.all(16.0),
            children: const [_InputField()],
          ),
        ),
      ),
    );
  }
}