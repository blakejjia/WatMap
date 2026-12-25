import 'package:material_ui/material_ui.dart';
import 'package:watmap/backend/services/github_issue_service.dart';
import 'package:watmap/frontend/theme/app_theme.dart';
import 'package:watmap/main.dart';

part 'components/input_field.dart';

class ReportRoutePage extends StatelessWidget {
  const ReportRoutePage({super.key});

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(title: const Text('Report a new route')),
      body: LayoutBuilder(
        builder: (context, constraints) {
          final horizontalPadding = AppBreakpoints.pageHorizontalPadding(
            constraints.maxWidth,
          );

          return Center(
            child: ConstrainedBox(
              constraints: const BoxConstraints(
                maxWidth: AppBreakpoints.contentMaxWidth,
              ),
              child: ListView(
                padding: EdgeInsets.fromLTRB(
                  horizontalPadding,
                  AppSpacing.md,
                  horizontalPadding,
                  AppSpacing.xl + MediaQuery.paddingOf(context).bottom,
                ),
                children: const [_InputField()],
              ),
            ),
          );
        },
      ),
    );
  }
}